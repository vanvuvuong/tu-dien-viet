#!/usr/bin/env python3
"""OCR workbench: python3 tools/review.py --host 0.0.0.0 --pdf /path/to/book.pdf"""
import argparse
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse
from urllib.request import urlopen

from review_store import Conflict, ReviewStore

ROOT = Path(__file__).resolve().parents[1]
STATIC = Path(__file__).resolve().parent / "review_ui"


class Handler(BaseHTTPRequestHandler):
    def __init__(self, *args, store, pdf, assets, token, **kwargs):
        self.store, self.pdf, self.assets, self.token = store, pdf, assets, token
        super().__init__(*args, **kwargs)

    def respond(self, body, mime="application/json; charset=utf-8", status=200):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' blob:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def allowed_host(self):
        try:
            host = urlparse("http://" + self.headers.get("Host", "")).hostname
        except ValueError:
            return False
        if not host:
            return False
        return self.server.allow_remote or host in {"127.0.0.1", "::1", "localhost"}

    def do_GET(self):
        if not self.allowed_host():
            self.respond({"error": "Host is not allowed on this listener"}, status=403)
            return
        route = urlparse(self.path)
        query = {key: values[0] for key, values in parse_qs(route.query).items()}
        try:
            if route.path == "/api/session":
                self.respond(dict(token=self.token, stats=self.store.stats(), pdf=bool(self.pdf),
                                  source=self.store.source.name, license="AGPL-3.0-or-later",
                                  network_access=self.server.allow_remote))
            elif route.path == "/api/list":
                self.respond(self.store.listing(query.get("q", ""), query.get("queue", "needs"),
                    int(query.get("offset", 0)), int(query.get("limit", 40)), query.get("body") == "1"))
            elif route.path == "/api/entry":
                self.respond(self.store.group(query["id"]))
            elif route.path == "/api/image":
                self.respond(self.image(int(query["page"]), query.get("id"), query.get("crop", "1") == "1"), "image/png")
            elif route.path == "/source.tar.gz":
                from export_source import export_source
                target = self.store.database.parent / "source.tar.gz"
                with self.server.source_lock:
                    export_source(target)
                    body = target.read_bytes()
                self.respond(body, "application/gzip")
            elif route.path in {"/", "/app.js", "/style.css"}:
                name = "index.html" if route.path == "/" else route.path[1:]
                mime = {"index.html": "text/html; charset=utf-8", "app.js": "text/javascript; charset=utf-8", "style.css": "text/css; charset=utf-8"}[name]
                self.respond((STATIC / name).read_bytes(), mime)
            else:
                self.respond({"error": "Not found"}, status=404)
        except (ValueError, KeyError) as error:
            self.respond({"error": str(error)}, status=400)
        except Exception as error:
            self.log_error("%s", error)
            self.respond({"error": str(error)}, status=500)

    def do_POST(self):
        origin = self.headers.get("Origin")
        if not self.allowed_host() or self.headers.get("X-Review-Token") != self.token or (origin and origin != "http://" + self.headers.get("Host", "")):
            self.respond({"error": "Reload the local workbench before saving"}, status=403)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4 * 1024 * 1024:
                raise ValueError("Yêu cầu quá lớn hoặc thiếu dữ liệu.")
            data = json.loads(self.rfile.read(size))
            route = urlparse(self.path).path
            identifier = None
            result = {}
            if route == "/api/save":
                identifier = self.store.save(data["edits"], data.get("state"))
                with self.store.connect() as db:
                    result["revisions"] = {edit["id"]: self.store._row(db, edit["id"])["revision"] for edit in data["edits"]}
            elif route == "/api/state":
                self.store.change_state(data["id"], data["revision"], data["state"])
                identifier = data["id"]
            elif route == "/api/merge":
                identifier = self.store.merge_previous(data["id"], data["revision"])
            elif route == "/api/split":
                identifier = self.store.split(data["id"], data["revision"], data["offset"], data["headword"])
            elif route in {"/api/undo", "/api/redo"}:
                identifier = self.store.undo(redo=route.endswith("redo"))
            elif route == "/api/spell":
                headword = data.get("headword", "")
                body = data.get("body", "")
                if not isinstance(headword, str) or not isinstance(body, str):
                    raise ValueError("Dữ liệu kiểm tra chính tả không hợp lệ.")
                if len(headword) > 300 or len(body) > 500_000:
                    raise ValueError("Văn bản kiểm tra quá dài.")
                result = {"issues": self.store.spell(headword, body)}
            elif route == "/api/export":
                with self.server.export_lock:
                    result = self.store.export(self.store.database.parent / "export", self.assets)
            else:
                self.respond({"error": "Not found"}, status=404)
                return
            response = dict(id=identifier, **result)
            if route != "/api/spell":
                response["stats"] = self.store.stats()
            self.respond(response)
        except Conflict as error:
            self.respond({"error": str(error)}, status=409)
        except (ValueError, KeyError) as error:
            self.respond({"error": str(error)}, status=400)
        except Exception as error:
            self.log_error("%s", error)
            self.respond({"error": str(error)}, status=500)

    def image(self, page, identifier, crop):
        with self.server.scan_lock:
            return self._image(page, identifier, crop)

    def _image(self, page, identifier, crop):
        if not self.pdf:
            raise ValueError("Khởi động công cụ với --pdf để xem ảnh scan.")
        sys.path.insert(0, str(ROOT / ".tooling/python"))
        import pymupdf
        from PIL import Image, ImageDraw
        with pymupdf.open(self.pdf) as document:
            if not 1 <= page <= len(document):
                raise ValueError("Số trang không hợp lệ.")
            pixels = document[page - 1].get_pixmap(matrix=pymupdf.Matrix(300 / 72, 300 / 72),
                                                colorspace=pymupdf.csRGB, alpha=False)
        image = Image.frombytes("RGB", (pixels.width, pixels.height), pixels.samples)
        boxes = []
        if identifier:
            with self.store.connect() as db:
                record = json.loads(self.store._row(db, identifier)["record"])
            boxes = [line["bbox"] for line in record.get("lines", []) if line.get("page") == page and line.get("bbox")]
        if boxes:
            draw = ImageDraw.Draw(image)
            for index, box in enumerate(boxes):
                draw.rectangle(tuple(box), outline="#d8473b" if index == 0 else "#6aa6ad", width=3 if index == 0 else 1)
            if crop:
                box = (max(0, min(b[0] for b in boxes) - 65), max(0, min(b[1] for b in boxes) - 100),
                       min(image.width, max(b[2] for b in boxes) + 65), min(image.height, max(b[3] for b in boxes) + 100))
                image = image.crop(box)
        output = io.BytesIO()
        image.save(output, format="PNG")
        return output.getvalue()


def make_server(store, pdf=None, assets=None, port=8765, host="127.0.0.1", session_token=None):
    token = session_token or secrets.token_urlsafe(32)
    handler = partial(Handler, store=store, pdf=pdf, assets=assets, token=token)
    server = ThreadingHTTPServer((host, port), handler)
    server.scan_lock = threading.Lock()
    server.source_lock = threading.Lock()
    server.export_lock = threading.Lock()
    server.allow_remote = host not in {"127.0.0.1", "::1", "localhost"}
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "data/processed/entries.jsonl")
    parser.add_argument("--workdb", type=Path, default=ROOT / "data/review/workbench.sqlite")
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--assets", type=Path, default=ROOT / "app/src/main/assets")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="0.0.0.0", help="Listen address; use 0.0.0.0 for network access")
    parser.add_argument("--background", action="store_true")
    parser.add_argument("--restart", action="store_true", help="Restart the managed background process, retaining its browser session")
    args = parser.parse_args()
    if not args.input.is_file():
        parser.error("Không tìm thấy JSONL đầu vào.")
    if args.pdf and not args.pdf.is_file():
        parser.error("Không tìm thấy PDF.")
    if args.background:
        args.workdb.parent.mkdir(parents=True, exist_ok=True)
        environment = os.environ.copy()
        pid_file = args.workdb.parent / "server.pid"
        if args.restart and pid_file.exists():
            pid = int(pid_file.read_text())
            process_path = Path(f"/proc/{pid}/cmdline")
            if process_path.exists():
                arguments = process_path.read_bytes().decode(errors="replace").split("\0")
                command_line = " ".join(arguments)
                if "review.py" not in command_line or str(args.workdb.resolve()) not in command_line:
                    parser.error("PID không thuộc phiên hiệu đính này; không dừng tiến trình khác.")
                old_port = arguments[arguments.index("--port") + 1] if "--port" in arguments else "8765"
                if old_port != str(args.port):
                    parser.error("PID đang dùng cổng khác; không dừng phiên đó.")
                with urlopen(f"http://127.0.0.1:{args.port}/api/session", timeout=10) as response:
                    environment["TUDIEN_REVIEW_TOKEN"] = json.load(response)["token"]
                os.kill(pid, signal.SIGINT)
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    try:
                        with socket.create_connection(("127.0.0.1", args.port), timeout=.2):
                            time.sleep(.1)
                    except OSError:
                        break
                else:
                    parser.error("Phiên cũ chưa dừng; chưa tạo tiến trình mới.")
        try:
            with socket.create_connection(("127.0.0.1", args.port), timeout=.3):
                port_busy = True
        except OSError:
            port_busy = False
        if port_busy:
            parser.error("Cổng đang được dùng. Dùng --restart với đúng thư mục làm việc để cập nhật phiên đã chạy.")
        command = [sys.executable, "-B", str(Path(__file__).resolve()), "--input", str(args.input),
                    "--workdb", str(args.workdb), "--assets", str(args.assets), "--port", str(args.port), "--host", args.host]
        if args.pdf:
            command += ["--pdf", str(args.pdf)]
        with (args.workdb.parent / "server.log").open("ab") as log:
            process = subprocess.Popen(command, env=environment, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        (args.workdb.parent / "server.pid").write_text(str(process.pid))
        print(f"Starting workbench on {args.host}:{args.port} (PID {process.pid})")
        return
    store = ReviewStore(args.input, args.workdb)
    server = make_server(store, args.pdf, args.assets, args.port, args.host, os.environ.get("TUDIEN_REVIEW_TOKEN"))
    print(f"OCR workbench listening on {args.host}:{server.server_port}", flush=True)
    print(f"Working database: {args.workdb}; original JSONL is not modified.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
