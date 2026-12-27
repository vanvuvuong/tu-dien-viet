import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from review import make_server
from review_store import ReviewStore


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        source = root / "source.jsonl"
        source.write_text(json.dumps(dict(id="a", headword="ánh sáng", body="d. Nội dung.", page=23, review_flags=["weak_boundary"])))
        self.store = ReviewStore(source, root / "work.sqlite")
        self.server = make_server(self.store, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def stop(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()

    def request(self, path, data=None, headers=None):
        request = Request(self.base + path, data=json.dumps(data).encode() if data is not None else None, headers=headers or {})
        with urlopen(request, timeout=10) as response:
            return response.status, response.read(), response.headers

    def test_static_ui_and_session(self):
        _, page, headers = self.request("/")
        self.assertIn("Hiệu đính từ điển", page.decode())
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        _, body, _ = self.request("/api/session")
        session = json.loads(body)
        self.assertTrue(session["token"])
        self.assertEqual(session["stats"]["queue"], 1)

    def test_mutations_require_same_origin_session_token_and_return_revisions(self):
        edit = dict(id="a", revision=1, headword="ánh sáng", body="d. Đã sửa.", homonym=0, eligible=True)
        with self.assertRaises(HTTPError) as error:
            self.request("/api/save", dict(edits=[edit]))
        self.assertEqual(error.exception.code, 403)
        error.exception.close()
        session = json.loads(self.request("/api/session")[1])
        headers = {"Content-Type": "application/json", "X-Review-Token": session["token"]}
        with self.assertRaises(HTTPError) as error:
            self.request("/api/save", dict(edits=[edit]), dict(headers, Origin="https://unrelated.invalid"))
        self.assertEqual(error.exception.code, 403)
        error.exception.close()
        result = json.loads(self.request("/api/save", dict(edits=[edit], state="reviewed"), headers)[1])
        self.assertEqual(result["revisions"]["a"], 2)
        with self.assertRaises(HTTPError) as error:
            self.request("/api/save", dict(edits=[edit]), headers)
        self.assertEqual(error.exception.code, 409)
        error.exception.close()
        self.assertEqual(self.store.group("a")["entries"][0]["record"]["body"], "d. Đã sửa.")

    def test_spell_endpoint_returns_suggestions_and_mechanical_issues(self):
        session = json.loads(self.request("/api/session")[1])
        headers = {"Content-Type": "application/json", "X-Review-Token": session["token"]}
        status, body, _ = self.request("/api/spell", {"headword": "màuu", "body": "d.  Nội dung , sai,đúng."}, headers)
        self.assertEqual(status, 200)
        issues = json.loads(body)["issues"]
        kinds = {issue["kind"] for issue in issues}
        self.assertIn("unknown_word", kinds)
        self.assertIn("double_space", kinds)
        self.assertIn("space_before_punctuation", kinds)
        self.assertIn("missing_space_after_punctuation", kinds)
        suggestion = next(issue for issue in issues if issue["kind"] == "unknown_word")
        self.assertEqual(suggestion["token"], "màuu")
        self.assertIn("màu", suggestion["suggestions"])

    def test_network_listener_accepts_real_host_names(self):
        public = make_server(self.store, port=0, host="0.0.0.0")
        thread = threading.Thread(target=public.serve_forever, daemon=True)
        thread.start()
        try:
            request = Request(f"http://127.0.0.1:{public.server_port}/api/session", headers={"Host": "192.168.122.18:8765"})
            with urlopen(request, timeout=10) as response:
                self.assertTrue(json.loads(response.read())["network_access"])
        finally:
            public.shutdown(); public.server_close(); thread.join()


if __name__ == "__main__":
    unittest.main()
