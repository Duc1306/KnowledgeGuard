"""Diễn tập khôi phục: dựng một kho tạm qua API ở chế độ server, sao lưu, khôi phục rồi mở lại kho mới.

Chỉ dùng dữ liệu giả lập và thư mục tạm, không đụng tới kho hay bản sao lưu đang có. Cần cài phần dev.
Chạy: python scripts/restore_drill.py
"""

import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
WORD_FILE = ROOT / "tests/fixtures/quy-che-word.docx"
AS_OF = "2027-01-04"
PASSWORD = "mật khẩu diễn tập 2027"


class DrillError(Exception):
    """Một bước diễn tập không ra kết quả mong đợi."""


def check(condition: bool, step: str) -> None:
    if not condition:
        raise DrillError(step)
    print(f"- {step}")


def environment(db: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("KG_") and not k.endswith("_API_KEY")}
    env.pop("AWS_BEARER_TOKEN_BEDROCK", None)
    env |= {"PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1", "KG_DB": str(db), "KG_JUDGE": "rules"}
    return env | {"KG_MODE": "server", "KG_AUTH": "password", "KG_PUBLIC_URL": "https://kg.example.vn"}


def run(db: Path, module: str, *args: object, stdin: str = "") -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", f"knowledgeguard.{module}", *map(str, args)]
    return subprocess.run(command, env=environment(db), input=stdin, capture_output=True, encoding="utf-8")


@contextmanager
def server(db: Path) -> Iterator[str]:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    command = [sys.executable, "-m", "uvicorn", "knowledgeguard.api:app", "--port", str(port)]
    with (db.parent / "api.log").open("w", encoding="utf-8") as log:
        api = subprocess.Popen(command, env=environment(db), stdout=log, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}/api"
    try:
        for _ in range(200):
            if api.poll() is not None:
                raise DrillError((db.parent / "api.log").read_text(encoding="utf-8"))
            try:
                httpx.get(f"{url}/health", trust_env=False)
                break
            except httpx.TransportError:
                time.sleep(0.1)
        yield url
    finally:
        api.terminate()
        api.wait(10)
        _wait_until_closed(db.parent / "api.log")


def _wait_until_closed(log: Path) -> None:
    """Trên Windows, `python.exe` của .venv mở thêm một tiến trình con và tiến trình đó tắt sau một chút."""
    for _ in range(50):
        try:
            log.unlink()
            return
        except PermissionError:
            time.sleep(0.1)
    raise DrillError(f"API chưa tắt hẳn, vẫn đang giữ {log}")


def signed_in(url: str, username: str) -> httpx.Client:
    """Cookie có `Secure` không tự được gửi qua http, nên ở đây gửi tay như proxy https sẽ chuyển tới."""
    client = httpx.Client(base_url=url, trust_env=False, timeout=60)
    login = client.post("/session", json={"username": username, "password": PASSWORD})
    login.raise_for_status()
    client.headers["Cookie"] = f"kg_session={login.cookies['kg_session']}"
    return client


def upload(hr: httpx.Client, name: str, content: bytes, **fields: str) -> None:
    hr.post("/documents", files={"file": (name, content)}, data=fields).raise_for_status()


def fill(hr: httpx.Client) -> str:
    """Tài liệu dev, bản chỉ dành cho HR, file Word gốc và ba quyết định. Trả về cảnh báo của file Word."""
    for path in sorted((ROOT / "data/docs/dev").glob("*.md")):
        upload(hr, path.name, path.read_bytes())
    faq = (ROOT / "data/docs/dev/FAQ-HN.md").read_text(encoding="utf-8").splitlines()
    faq = ["version: v9\nvisible_to: hr" if line.startswith("version:") else line for line in faq]
    upload(hr, "FAQ-HN.md", "\n".join(faq).encode())
    meta = {"doc_id": "QC-LH", "version": "v1", "title": "Quy chế làm việc linh hoạt"}
    meta |= {"owner": "Hành chính Hà Nội", "effective_from": "2026-01-01"}
    readers = ["hr", "doc_owner", "ai_team", "staff"]
    upload(hr, WORD_FILE.name, WORD_FILE.read_bytes(), meta=json.dumps(meta | {"visible_to": readers}))
    upload(hr, "HR-02.md", (ROOT / "data/updates/dev/HR-02.md").read_bytes(), authoritative="true")
    scanned = hr.post("/scans", json={"doc_id": "HR-02", "as_of": AS_OF})
    scanned.raise_for_status()
    alerts = scanned.json()["alerts"]
    word = next(a["alert_id"] for a in alerts if a["target"]["doc_id"] == "QC-LH" and a["proposed_text"])
    others = sorted(a["alert_id"] for a in alerts if a["alert_id"] != word)
    for alert_id, decision in ((word, "approve"), (others[0], "exception"), (others[1], "verify")):
        body = {"decision": decision, "note": f"Diễn tập {decision}"}
        hr.post(f"/alerts/{alert_id}/decisions", json=body).raise_for_status()
    return word


def seen(client: httpx.Client, word_alert: str | None = None) -> dict[str, object]:
    """Những gì người dùng thấy, để so trước và sau khi khôi phục."""
    paths = ["/documents", "/alerts"]
    if word_alert:
        paths += ["/accounts", "/documents/HR-02/versions/v2"]
    views: dict[str, object] = {}
    for path in paths:
        response = client.get(path)
        response.raise_for_status()
        views[path] = response.json()
    if word_alert:
        draft = client.get(f"/alerts/{word_alert}/fix")
        draft.raise_for_status()
        views["Bản sửa Word dựng từ file gốc"] = _word_parts(draft.content)
    return views


def _word_parts(content: bytes) -> dict[str, bytes]:
    """Nội dung từng phần của file Word, bỏ thời điểm tạo bản sửa vì mỗi lần tải một khác."""
    with zipfile.ZipFile(io.BytesIO(content)) as word:
        return {name: re.sub(rb'w:date="[^"]*"', b"", word.read(name)) for name in word.namelist()}


def drill(folder: Path) -> None:
    old, new = folder / "may-cu/kho.db", folder / "may-moi/kho.db"
    old.parent.mkdir()
    new.parent.mkdir()
    for username, role in (("lan", "hr"), ("tu", "staff")):
        who = ["add", username, "--name", username, "--role", role, "--password-stdin"]
        added = run(old, "accounts", *who, stdin=PASSWORD)
        if added.returncode:
            raise DrillError(added.stderr)
    with server(old) as url:
        hr, staff = signed_in(url, "lan"), signed_in(url, "tu")
        word = fill(hr)
        before = seen(hr, word)
        check(len(before["/documents"]) >= 16, "Dựng kho tạm qua API ở chế độ server")
        saved = run(old, "maintenance", "backup")
        check(saved.returncode == 0, "Sao lưu trong lúc máy chủ đang chạy")
        print(saved.stdout)
        copy = next((old.parent / "sao-luu").glob("*.db"))
        # Những việc xảy ra sau khi sao lưu sẽ mất khi khôi phục. Lệnh đối chiếu phải chỉ ra được.
        upload(hr, "CT-02.md", (ROOT / "data/updates/dev/CT-02.md").read_bytes())
        hr.patch("/accounts/tu", json={"active": False}).raise_for_status()
        check(
            staff.get("/documents").status_code == 401, "Khóa tài khoản thì phiên đang mở mất hiệu lực ngay"
        )

    started = time.perf_counter()
    restored = run(new, "maintenance", "restore", copy, new)
    check(restored.returncode == 0, f"Khôi phục sang file mới và đối chiếu khớp: {restored.stderr}")
    copied = time.perf_counter() - started
    print(restored.stdout)
    with server(new) as url:
        ready = time.perf_counter() - started
        stale = httpx.get(f"{url}/documents", headers={"Cookie": hr.headers["Cookie"]}, trust_env=False)
        check(stale.status_code == 401, "Phiên cũ không dùng được trên kho khôi phục")
        hr, staff = signed_in(url, "lan"), signed_in(url, "tu")
        after = seen(hr, word)
        for name, view in before.items():
            check(after[name] == view, f"{name} giống hệt trước khi sao lưu")
        hidden = next(doc for doc in seen(staff)["/documents"] if doc["doc_id"] == "FAQ-HN")
        check(not hidden["readable"], "FAQ-HN vẫn chỉ dành cho HR sau khi khôi phục")
    lost = run(new, "maintenance", "compare", old, new)
    check(lost.returncode == 1 and "CT-02" in lost.stdout, "Đối chiếu nêu tài liệu thêm sau khi sao lưu")
    check("tu: active 0 khác 1" in lost.stdout, "Đối chiếu nêu tài khoản đã khóa nay mở lại")
    print(lost.stdout)
    again = run(new, "maintenance", "restore", copy, new)
    check(again.returncode == 1 and "không ghi đè" in again.stderr, "Từ chối khôi phục đè lên kho đang có")
    print(f"Kho {old.stat().st_size / 1e6:.1f} MB. Lệnh khôi phục và đối chiếu mất {copied:.1f} giây.")
    print(f"Từ lúc bắt đầu khôi phục tới khi API mới trả lời mất {ready:.1f} giây.")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="kg-dien-tap-") as folder:
        try:
            drill(Path(folder))
        except (DrillError, httpx.HTTPError) as error:
            print(f"Không đạt: {error}", file=sys.stderr)
            return 1
    print("Đạt.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
