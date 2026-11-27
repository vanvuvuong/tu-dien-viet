#!/usr/bin/env python3
"""Smoke-test on the dedicated tu-dien-api23 AVD. Clears this test app's data."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SDK = ROOT / ".tooling/android-sdk"
PACKAGE = "vn.offline.tudien"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boot", action="store_true", help="Boot the dedicated local Android 6 AVD")
    parser.add_argument("--serial", default="emulator-5580")
    parser.add_argument("--software", action="store_true", help="Use software CPU emulation if KVM is incompatible")
    parser.add_argument("--speech", action="store_true", help="Also test speech controls; requires an installed offline Vietnamese voice")
    args = parser.parse_args()
    if args.serial != "emulator-5580":
        parser.error("This reset-based test is restricted to the dedicated emulator-5580")
    env = os.environ.copy()
    env.update(ANDROID_HOME=str(SDK), ANDROID_USER_HOME=str(ROOT / ".cache/android"),
               ANDROID_AVD_HOME=str(ROOT / ".cache/android/avd"))
    runtime = ROOT / ".tooling/emulator-runtime/usr/lib64"
    env["LD_LIBRARY_PATH"] = f"{runtime}:{runtime}/pulseaudio"
    report_dir = ROOT / "dist"
    report_dir.mkdir(exist_ok=True)
    outcomes = []
    completed = False
    emulator = None

    def adb(*arguments, check=True, binary=False):
        return subprocess.run([str(SDK / "platform-tools/adb"), "-s", args.serial, *arguments],
                              env=env, check=check, capture_output=True, text=not binary, timeout=45)

    def ui():
        adb("shell", "uiautomator", "dump", "/sdcard/tu-dien-ui.xml")
        text = adb("exec-out", "cat", "/sdcard/tu-dien-ui.xml").stdout
        return ET.fromstring(text[text.index("<?xml"):]).findall(".//node")

    def find(rid=None, text=None, contains=None, description=None, enabled=None):
        for node in ui():
            if rid is not None:
                full = rid if ":id/" in rid else PACKAGE + ":id/" + rid
                if node.get("resource-id") != full:
                    continue
            value = node.get("text", "")
            if enabled is not None and (node.get("enabled") == "true") != enabled:
                continue
            if description is not None and node.get("content-desc") != description:
                continue
            if text is not None and value.casefold() != text.casefold():
                continue
            if contains is not None and contains.casefold() not in value.casefold():
                continue
            return node
        return None

    def wait_node(**kwargs):
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            node = find(**kwargs)
            if node is not None:
                return node
            time.sleep(.3)
        raise AssertionError(f"UI node not found: {kwargs}")

    def tap(**kwargs):
        node = wait_node(enabled=True, **kwargs)
        x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds")))
        adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))

    def word(expected=None, different=None):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            node = find(rid="card_word")
            if node is not None:
                value = node.get("text")
                if (value not in ["", "Đang tải…", "Chưa có từ"] and
                    (expected is None or value == expected) and
                    (different is None or value != different)):
                    return value
            time.sleep(.15)
        raise AssertionError(f"No matching word displayed: expected={expected!r}, different={different!r}")

    def launch():
        adb("shell", "am", "force-stop", PACKAGE)
        adb("shell", "am", "start", "-W", "-n", PACKAGE + "/.MainActivity")
        wait_node(rid="dataset_label", contains="mục")

    def query(value):
        node = wait_node(rid="query")
        length = len(node.get("text", ""))
        tap(rid="query")
        adb("shell", "input", "keyevent", "123")
        if length:
            adb("shell", "input", "keyevent", *(["67"] * length))
        adb("shell", "input", "text", value.replace(" ", "%s"))
        adb("shell", "input", "keyevent", "4")

    def passed(name):
        outcomes.append(name)
        print("PASS:", name, flush=True)

    def screenshot(name):
        (report_dir / name).write_bytes(adb("exec-out", "screencap", "-p", binary=True).stdout)

    try:
        if args.boot:
            with (ROOT / ".cache/emulator-smoke.log").open("wb") as log:
                binary = ROOT / ".tooling/emulator-api23/emulator/emulator"
                if not binary.exists():
                    binary = SDK / "emulator/emulator"
                command = [str(binary), "-avd", "tu-dien-api23", "-port", "5580",
                    "-no-window", "-no-audio", "-no-snapshot", "-no-boot-anim", "-gpu", "swiftshader_indirect",
                    "-feature", "-Vulkan", "-memory", "1024", "-cores", "2"]
                if args.software:
                    command += ["-accel", "off"]
                emulator = subprocess.Popen(command,
                    env=env, stdout=log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 240
        while time.monotonic() < deadline:
            if emulator is not None and emulator.poll() is not None:
                raise RuntimeError(f"Emulator exited with code {emulator.returncode}; see .cache/emulator-smoke.log")
            result = adb("shell", "getprop", "sys.boot_completed", check=False)
            if result.returncode == 0 and result.stdout.strip() == "1":
                break
            time.sleep(2)
        else:
            raise TimeoutError("Android emulator did not boot")
        assert adb("shell", "getprop", "ro.build.version.sdk").stdout.strip() == "23"
        adb("shell", "input", "keyevent", "82")
        adb("shell", "settings", "put", "global", "airplane_mode_on", "1")
        adb("shell", "svc", "wifi", "disable")
        adb("install", "-r", str(ROOT / "app/build/outputs/apk/local/debug/app-local-debug.apk"))
        adb("shell", "pm", "clear", PACKAGE)
        launch()
        query("cai dat")
        tap(text="cài đặt")
        assert any("máy tính" in node.get("text", "") for node in ui())
        tap(description="Lưu từ")
        wait_node(description="Bỏ lưu từ")
        tap(rid="android:id/button1")
        passed("Android 6 launch, SQLite, accentless search and favorites")
        screenshot("search.png")
        tap(rid="tab_daily")
        daily = word()
        launch()
        word(expected=daily)
        passed("Daily word survives process restart")
        screenshot("daily.png")
        tap(rid="tab_random")
        first = word()
        tap(rid="next")
        second = word(different=first)
        tap(rid="previous")
        word(expected=first)
        wait_node(rid="next", enabled=True)
        node = wait_node(rid="card_scroll")
        x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds")))
        y = (y1 + y2) // 2
        adb("shell", "input", "swipe", str(x2 - 40), str(y), str(x1 + 40), str(y), "200")
        word(expected=second)
        tap(rid="random_word")
        third = word(different=second)
        tap(rid="previous")
        word(expected=second)
        launch()
        word(expected=second)
        tap(rid="next")
        word(expected=third)
        passed("Ordered Next, Random jump, Back history, swipe and restored forward branch")
        wait_node(rid="card_read_definition", text="Đọc giải nghĩa", enabled=True)
        if args.speech:
            tap(rid="card_read_definition")
            wait_node(rid="card_read_definition", text="Dừng đọc")
            tap(rid="random_word")
            word(different=third)
            wait_node(rid="card_read_definition", text="Đọc giải nghĩa", enabled=True)
            tap(rid="card_read_definition")
            wait_node(rid="card_read_definition", text="Dừng đọc")
            tap(rid="card_read_definition")
            wait_node(rid="card_read_definition", text="Đọc giải nghĩa")
            tap(rid="card_read_definition")
            wait_node(rid="card_read_definition", text="Dừng đọc")
            adb("shell", "input", "keyevent", "3")
            adb("shell", "am", "start", "-W", "-n", PACKAGE + "/.MainActivity")
            wait_node(rid="card_read_definition", text="Đọc giải nghĩa")
            passed("Definition speech toggle and stop on card change/background")
        screenshot("random.png")
        tap(rid="menu_button")
        tap(text="Từ đã lưu")
        wait_node(contains="cài đặt")
        tap(text="Đóng")
        passed("Favorites survive process restart")
        tap(rid="menu_button")
        tap(text="Nội dung và cấu tạo")
        tap(contains="Bảng chữ viết tắt")
        wait_node(text="Bảng chữ viết tắt")
        tap(text="Quay lại")
        wait_node(text="Nội dung và cấu tạo")
        tap(contains="Bảng chữ cái và thứ tự tra cứu")
        wait_node(text="Bảng chữ cái và thứ tự tra cứu")
        adb("shell", "input", "keyevent", "4")
        wait_node(text="Nội dung và cấu tạo")
        tap(text="Đóng")
        passed("Guide Back button and Android Back return to the guide menu")
        tap(rid="tab_search")
        tap(rid="search_body")
        query("thoi phong kien")
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            status = wait_node(rid="search_status").get("text", "")
            if "đầu mục" in status or "kết quả đầu tiên" in status:
                break
        else:
            raise AssertionError("FTS4 definition search failed")
        passed("FTS4 definition search on Android 6 in offline mode")
        tap(rid="menu_button")
        tap(text="Cài đặt")
        tap(text="Tối")
        tap(text="Xong")
        wait_node(rid="dataset_label", contains="mục")
        screenshot("dark.png")
        passed("Dark theme recreation")
        completed = True
    finally:
        error = sys.exc_info()[1]
        (report_dir / "android-smoke.json").write_text(json.dumps(dict(api=23,
            status="passed" if completed else "failed", passed=outcomes, speech_requested=args.speech,
            error=str(error) if error else None), ensure_ascii=False, indent=2) + "\n")
        if emulator is not None and emulator.poll() is None:
            adb("emu", "kill", check=False)
            try:
                emulator.wait(timeout=15)
            except subprocess.TimeoutExpired:
                emulator.kill()


if __name__ == "__main__":
    main()
