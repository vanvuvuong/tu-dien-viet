#!/usr/bin/env python3
"""Optional end-to-end browser test; uses a temporary corpus, not private edits."""
import json
from pathlib import Path
import sqlite3
import tempfile
import threading

from review import make_server
from review_store import ReviewStore
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        records = [
            dict(id="a", headword="ánh sáng", body="d. Nội dung ban đầu.\nánh sáng lạnh d. Ánh sáng từ phát quang.", page=23, review_flags=["weak_boundary"]),
            dict(id="b", headword="áp đảo", body="đg. Dồn vào thế không thể chống lại.", page=25, review_flags=["low_headword_confidence"]),
            dict(id="c1", headword="án", body="d. Một loại bàn.", homonym=1, page=22, review_flags=["homonym_or_ocr_collision"]),
            dict(id="c2", headword="án", body="d. Một quyết định của toà án.", homonym=2, page=22, review_flags=["homonym_or_ocr_collision"]),
        ]
        source = root / "source.jsonl"
        source.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in records), encoding="utf-8")
        original = source.read_bytes()
        store = ReviewStore(source, root / "work.sqlite")
        server = make_server(store, assets=root / "app-assets", port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        errors = []
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}")
                page.locator(".entry-card").first.wait_for()
                page.locator("#entry-list .list-item").filter(has_text="ánh sáng").click()
                expect(page.locator("#group-title")).to_have_text("ánh sáng")
                body = page.locator(".entry-card textarea[name=body]")
                corrected = "d. Nội dung đã sửa.\nánh sáng lạnh d. Ánh sáng từ phát quang."
                body.fill(corrected)
                expect(page.locator("#save-status")).to_have_text("Đã lưu tự động", timeout=10000)
                assert store.group("a")["entries"][0]["record"]["body"] == corrected
                print("PASS: browser autosave", flush=True)

                offset = corrected.index("ánh sáng lạnh")
                body.evaluate("(node, offset) => node.setSelectionRange(offset, offset)", offset)
                page.once("dialog", lambda dialog: dialog.accept("ánh sáng lạnh"))
                page.locator(".entry-card .split").click()
                expect(page.locator("#group-title")).to_have_text("ánh sáng lạnh")
                new_id = store.listing("ánh sáng lạnh", "all")["items"][0]["id"]
                assert store.group("a")["entries"][0]["record"]["body"] == "d. Nội dung đã sửa."
                page.locator("#undo").click()
                expect(page.locator("#group-title")).to_have_text("ánh sáng")
                assert store.group("a")["entries"][0]["record"]["body"] == corrected
                page.locator("#redo").click()
                expect(page.locator(".entry-card textarea[name=body]")).to_have_value("d. Nội dung đã sửa.")
                assert store.group(new_id)["entries"][0]["record"]["headword"] == "ánh sáng lạnh"
                print("PASS: browser split, undo and redo", flush=True)

                page.locator("#approve").click()
                expect(page.locator("#stat-done")).to_have_text("1")
                page.locator("#queue").select_option("homonyms")
                expect(page.locator("#group-title")).to_have_text("án")
                expect(page.locator(".entry-card")).to_have_count(2)
                page.keyboard.press("Control+Enter")
                expect(page.locator("#group-title")).to_have_text("Đã xong hàng chờ")
                assert store.stats()["states"]["reviewed"] == 3
                print("PASS: grouped homonym approval and keyboard shortcut", flush=True)

                page.locator("#queue").select_option("all")
                page.locator("#search").fill("anh sang")
                expect(page.locator("#list-count")).to_have_text("2 nhóm")
                page.locator("#export").click()
                expect(page.locator("#notice")).to_contain_text("Đã xuất", timeout=20000)
                assert (root / "app-assets/dictionary.sqlite").exists()
                with sqlite3.connect(root / "app-assets/dictionary.sqlite") as db:
                    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                assert source.read_bytes() == original
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth")
                assert not errors, errors
                output = ROOT / "dist"
                output.mkdir(exist_ok=True)
                (output / "review-browser-test.json").write_text(json.dumps(dict(status="passed", console_errors=errors,
                    checks=["autosave", "split", "undo", "redo", "group approval", "keyboard shortcuts", "accentless search", "export", "responsive layout", "original unchanged"]), indent=2))
                browser.close()
                print("PASS: accentless search, export, responsive layout; no browser errors", flush=True)
        finally:
            server.shutdown(); server.server_close(); thread.join()


if __name__ == "__main__":
    main()
