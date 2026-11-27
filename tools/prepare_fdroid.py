#!/usr/bin/env python3
"""Fill the F-Droid metadata template with a real public repository and full commit."""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]


def render(repo, commit, application_id="vn.offline.tudien"):
    url = urlparse(repo)
    if url.scheme != "https" or not url.netloc or url.username or url.password or not url.path.strip("/") or any(c.isspace() for c in repo):
        raise ValueError("Cần URL HTTPS công khai, không kèm tài khoản hoặc mật khẩu.")
    if not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", commit):
        raise ValueError("Cần mã commit đầy đủ 40 hoặc 64 ký tự hex, không dùng tên nhánh/tag.")
    if not re.fullmatch(r"(?:[a-z][a-z0-9_]*\.)+[a-z][a-z0-9_]*", application_id):
        raise ValueError("Application ID cần namespace hợp lệ do người duy trì chọn.")
    template = (ROOT / "fdroid/vn.offline.tudien.yml.in").read_text(encoding="utf-8")
    return template.replace("@REPO@", json.dumps(repo)).replace("@SOURCE@", json.dumps(repo.removesuffix(".git")))\
        .replace("@COMMIT@", json.dumps(commit.lower())).replace("@APPLICATION_PROPERTY@", json.dumps("fdroidApplicationId=" + application_id))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--application-id", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        result = render(args.repo, args.commit, args.application_id)
    except ValueError as error:
        parser.error(str(error))
    output = args.output or ROOT / "dist/fdroid" / (args.application_id + ".yml")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(result, encoding="utf-8")
    print(output)
