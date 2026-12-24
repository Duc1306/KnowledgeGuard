"""Cài đặt (lần đầu) rồi chạy KnowledgeGuard. Người dùng bấm đúp `KnowledgeGuard.cmd` để mở script này."""

import argparse
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from collections.abc import Mapping
from datetime import datetime
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
VENV_PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
LOGS = ROOT / ".audit" / "chay"
WEB_PORT = 3100
READY_SECONDS = 60
KEPT_DAYS = 14
WEB_SOURCES = ("app", "components", "lib", "package-lock.json", "next.config.ts", "proxy.ts")
PACKAGES = ("anthropic", "docx", "dotenv", "fastapi", "multipart", "openai", "pypdf", "uvicorn")
KEYS = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "AWS_BEARER_TOKEN_BEDROCK")
# Chỉ lấy các biến này từ `.env`. File mẫu có ngày giả định cho demo, dùng nhầm sẽ sai mọi kết luận.
LLM_SETTINGS = (*KEYS, "AWS_REGION", "KG_LLM", "KG_LLM_MODEL", "KG_JUDGE")
LLM_SETTINGS += ("KG_MAX_USD", "KG_MAX_CALLS", "KG_MAX_SECONDS")


class StartError(Exception):
    """Lý do chưa chạy được, kèm cách xử lý."""


def app_env(mode: str, base: Mapping[str, str], llm: Path | None) -> dict[str, str]:
    """Môi trường cho hai server. `llm` là file `.env` khi người dùng đã đồng ý dùng LLM."""
    env = {key: value for key, value in base.items() if not key.startswith("KG_") and key not in KEYS}
    env |= {"PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1", "KG_JUDGE": "rules"}
    if mode == "demo":
        env |= {"KG_AUTH": "demo", "KG_DB": str(ROOT / "knowledgeguard.db"), "KG_TODAY": "2027-01-04"}
    else:
        env |= {"KG_AUTH": "password", "KG_DB": base.get("KG_DB") or str(ROOT / "kho-that.db")}
    if llm is not None:
        env |= {key: value for key, value in _dotenv(llm).items() if key in LLM_SETTINGS and value}
    return env


def _dotenv(path: Path) -> dict[str, str | None]:
    from dotenv import dotenv_values  # chỉ có sau bước cài đặt

    return dotenv_values(path, encoding="utf-8")


def has_llm_key(path: Path) -> bool:
    return path.is_file() and any(_dotenv(path).get(key) for key in KEYS)


def needs_first_account(db: Path) -> bool:
    if not db.exists():
        return True
    connection = sqlite3.connect(db)
    try:
        return connection.execute("SELECT 1 FROM accounts LIMIT 1").fetchone() is None
    except sqlite3.OperationalError:  # kho chưa có bảng tài khoản
        return True
    finally:
        connection.close()


def back_up(db: Path, folder: Path, stamp: str, keep: int = 10) -> Path | None:
    """Chép kho bằng API của SQLite để không mất phần còn nằm trong file `-wal`.

    Giữ `keep` bản mới nhất và bản cuối của mỗi ngày gần đây, để mở nhiều lần trong một ngày không đẩy hết
    các bản tốt của những ngày trước ra ngoài.
    """
    if not db.exists():
        return None
    folder.mkdir(exist_ok=True)
    copy = folder / f"{db.stem}-{stamp}.db"
    source, target = sqlite3.connect(db), sqlite3.connect(copy)
    try:
        source.backup(target)
    except sqlite3.DatabaseError as error:
        target.close()
        copy.unlink()
        raise StartError(
            f"Kho {db} bị hỏng: {error}. Đổi tên file này để giữ lại, rồi chép bản mới nhất trong {folder}"
            f" ra thay và đặt tên là {db.name}."
        ) from error
    finally:
        source.close()
        target.close()
    copies = sorted(folder.glob(f"{db.stem}-????????-??????.db"))
    last_of_day = {path.stem[:-7]: path for path in copies}  # bỏ phần giờ, bản sau ghi đè bản trước
    for old in set(copies[:-keep]) - set(list(last_of_day.values())[-KEPT_DAYS:]):
        old.unlink()
    return copy


def needs_build(web: Path) -> bool:
    stamp = web / ".next" / "BUILD_ID"
    if not stamp.exists():
        return True
    built = stamp.stat().st_mtime
    sources = (web / name for name in WEB_SOURCES)
    files = (file for source in sources for file in (source.rglob("*") if source.is_dir() else [source]))
    return any(file.is_file() and file.stat().st_mtime > built for file in files)


def is_free(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) != 0


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _run(what: str, command: list[str], cwd: Path = ROOT) -> None:
    print(f"{what}. Việc này có thể mất vài phút.")
    if subprocess.run(command, cwd=cwd).returncode != 0:
        raise StartError(f"{what} không thành công. Đọc lỗi ở trên, kiểm tra mạng rồi chạy lại.")


def _prepare_python(argv: list[str]) -> int | None:
    """Trả về None khi Python đang chạy đã đủ thư viện. Nếu không thì cài rồi chạy lại bằng `.venv`."""
    if all(find_spec(name) for name in PACKAGES):
        return None
    in_venv = Path(sys.prefix).resolve() == (ROOT / ".venv").resolve()
    if not _runs(VENV_PYTHON, "-m", "pip", "--version"):
        # Lần cài trước có thể bị tắt giữa chừng, hoặc bản Python gốc đã bị gỡ. Khi đang chạy bằng chính
        # `.venv` thì không xóa nó được, chỉ thêm lại pip.
        create = ["ensurepip"] if in_venv else ["venv", "--clear", str(ROOT / ".venv")]
        _run("Đang tạo môi trường Python", [sys.executable, "-m", *create])
    if not _has_packages(VENV_PYTHON):
        _run("Đang cài thư viện Python", [str(VENV_PYTHON), "-m", "pip", "install", "-q", "-e", "."])
    if not _has_packages(VENV_PYTHON):
        raise StartError("Đã cài nhưng vẫn thiếu thư viện Python. Xóa thư mục .venv rồi chạy lại.")
    return subprocess.run([str(VENV_PYTHON), __file__, *argv]).returncode


def _runs(python: Path, *args: str) -> bool:
    return python.exists() and subprocess.run([str(python), *args], capture_output=True).returncode == 0


def _has_packages(python: Path) -> bool:
    return _runs(python, "-c", f"import {', '.join(PACKAGES)}")


def _prepare_web() -> str:
    node, npm = shutil.which("node"), shutil.which("npm")
    if node is None or npm is None:
        raise StartError("Máy chưa có Node.js. Cài bản LTS từ https://nodejs.org rồi chạy lại.")
    installed, wanted = WEB / "node_modules/.package-lock.json", WEB / "package-lock.json"
    if not installed.exists() or installed.stat().st_mtime < wanted.stat().st_mtime:
        _run("Đang cài thư viện giao diện", [npm, "ci"], WEB)
    if needs_build(WEB):
        _run("Đang dựng giao diện", [npm, "run", "-s", "build"], WEB)
    return node


def _ask(question: str, choices: Mapping[str, str]) -> str:
    while True:
        answer = input(question).strip().lower()
        if answer in choices:
            return choices[answer]
        print(f"Hãy gõ một trong các lựa chọn: {', '.join(key for key in choices if key)}.")


def _choose_mode() -> str:
    print("1. Dùng thử với tài liệu giả lập, không cần đăng nhập")
    print("2. Dùng với tài liệu thật, phải đăng nhập")
    return _ask("Chọn 1 hoặc 2 rồi nhấn Enter: ", {"1": "demo", "2": "that"})


def _choose_llm() -> Path | None:
    path = ROOT / ".env"
    if not has_llm_key(path):
        return None
    print(
        "\nFile .env có khóa LLM. Khi dùng LLM, nội dung tài liệu được gửi tới nhà cung cấp và có tính phí."
    )
    return _ask("Dùng LLM trong lần chạy này? (c/k, Enter là không): ", {"c": path, "k": None, "": None})


def _add_first_account(env: dict[str, str]) -> None:
    print("\nKho này chưa có tài khoản. Tạo tài khoản HR đầu tiên.")
    while needs_first_account(Path(env["KG_DB"])):
        username = input("Tên đăng nhập, không dấu, ví dụ lan: ").strip()
        name = input("Tên hiển thị, ví dụ Nguyễn Thị Lan: ").strip()
        command = [sys.executable, "-m", "knowledgeguard.accounts", "add", username, "--name", name]
        subprocess.run([*command, "--role", "hr"], cwd=ROOT, env=env)


def _open(name: str, command: list[str], cwd: Path, env: dict[str, str]) -> subprocess.Popen:
    with (LOGS / f"{name}.log").open("w", encoding="utf-8") as log:
        return subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT)


def _wait_until_ready(url: str, servers: dict[str, subprocess.Popen]) -> None:
    # Máy công ty thường có proxy. Địa chỉ trên chính máy này không được đi qua proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + READY_SECONDS
    while time.monotonic() < deadline:
        _require_running(servers)
        try:
            with opener.open(url, timeout=2):
                return
        except (urllib.error.URLError, OSError):
            time.sleep(0.3)
    raise StartError(f"Chờ {READY_SECONDS} giây mà ứng dụng chưa trả lời. Xem các file trong {LOGS}.")


def _require_running(servers: dict[str, subprocess.Popen]) -> None:
    for name, server in servers.items():
        if server.poll() is not None:
            log = LOGS / f"{name}.log"
            tail = "\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-5:])
            raise StartError(f"Phần {name} đã dừng.\n{tail}\nXem đầy đủ trong {log}.")


def _serve(env: dict[str, str], node: str, open_browser: bool) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    api_port, address = _free_port(), f"http://127.0.0.1:{WEB_PORT}"
    api = [sys.executable, "-m", "uvicorn", "knowledgeguard.api:app", "--port", str(api_port)]
    # Chỉ nhận người mở từ chính máy này, vì http không mã hóa mật khẩu trên mạng.
    web = [node, "--import", "./scripts/no-telemetry.mjs", "node_modules/next/dist/bin/next", "start"]
    web += ["-p", str(WEB_PORT), "-H", "127.0.0.1"]
    servers: dict[str, subprocess.Popen] = {}
    try:
        servers["api"] = _open("api", api, ROOT, env)
        servers["web"] = _open("web", web, WEB, {**env, "KG_API_URL": f"http://127.0.0.1:{api_port}"})
        _wait_until_ready(f"{address}/api/health", servers)
        print(f"\nKnowledgeGuard đang chạy ở {address}")
        print("Giữ cửa sổ này mở trong lúc dùng. Nhấn Ctrl+C để dừng.")
        if open_browser:
            webbrowser.open(address)
        while True:
            _require_running(servers)
            time.sleep(1)
    finally:
        for server in servers.values():
            server.terminate()
        for server in servers.values():
            server.wait(10)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Cài đặt và chạy KnowledgeGuard trên máy này.")
    parser.add_argument("--mode", choices=("demo", "that"), help="bỏ qua câu hỏi chọn chế độ")
    parser.add_argument("--no-browser", action="store_true", help="không tự mở trình duyệt")
    args = parser.parse_args(argv)
    try:
        if (code := _prepare_python(argv)) is not None:
            return code
        if not is_free(WEB_PORT):
            raise StartError(f"Cổng {WEB_PORT} đang bận. Có thể KnowledgeGuard đang chạy ở một cửa sổ khác.")
        node = _prepare_web()
        mode = args.mode or _choose_mode()
        env = app_env(mode, os.environ, _choose_llm() if args.mode is None else None)
        if mode == "that":
            db = Path(env["KG_DB"])
            if copy := back_up(db, db.parent / "sao-luu", datetime.now().strftime("%Y%m%d-%H%M%S")):
                print(f"Đã sao lưu kho vào {copy}")
            if needs_first_account(db):
                _add_first_account(env)
        _serve(env, node, open_browser=not args.no_browser)
    except StartError as error:
        print(f"\nChưa chạy được: {error}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nĐã dừng KnowledgeGuard.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
