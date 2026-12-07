"""Chạy toàn bộ Visual QC Agent bằng MỘT lệnh (chỉ dùng thư viện chuẩn của Python).

    python run.py                 # Windows: có thể bấm đúp run.bat
    python run.py --port 8080     # đổi cổng
    python run.py --no-browser    # không tự mở trình duyệt
    python run.py --reinstall     # cài lại thư viện
    python run.py --reset-demo    # tạo lại dữ liệu demo

Lần đầu: kiểm tra Python 3.10-3.12, tạo .venv, cài torch CPU + requirements.txt, tạo .env,
tạo dữ liệu demo, chạy server và mở trình duyệt. Các lần sau bỏ qua bước cài, khởi động trong vài giây.
"""
import argparse
import hashlib
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
IS_WIN = os.name == "nt"
VPY = VENV / ("Scripts/python.exe" if IS_WIN else "bin/python")
STAMP = VENV / ".qc_installed"
TORCH_INDEX = "https://download.pytorch.org/whl/cpu"
OK_VERSIONS = [(3, 12), (3, 11), (3, 10)]

try:  # Windows console: in được tiếng Việt
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def say(msg=""):
    print(msg, flush=True)


def step(n, msg):
    say(f"\n[{n}] {msg}")


def die(msg):
    say(f"\n[LỖI] {msg}")
    sys.exit(1)


def child_env():
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("PYTHONHOME", None)
    return env


def run(cmd, **kw):
    r = subprocess.run([str(c) for c in cmd], cwd=ROOT, env=child_env(), **kw)
    return r.returncode


# ---------------------------------------------------------------- Python version
def find_other_python():
    """Interpreter 3.10-3.12 khác trên máy (nếu python đang chạy không hợp lệ)."""
    cands = []
    if IS_WIN and shutil.which("py"):
        cands += [["py", f"-{a}.{b}"] for a, b in OK_VERSIONS]
    for a, b in OK_VERSIONS:
        exe = shutil.which(f"python{a}.{b}")
        if exe:
            cands.append([exe])
    for c in cands:
        try:
            out = subprocess.run(c + ["-c", "import sys;print('%d.%d'%sys.version_info[:2])"],
                                 capture_output=True, text=True, timeout=20)
        except Exception:
            continue
        if out.returncode == 0 and tuple(map(int, out.stdout.strip().split("."))) in OK_VERSIONS:
            return c
    return None


def ensure_python_version():
    cur = sys.version_info[:2]
    if cur in OK_VERSIONS:
        return
    other = find_other_python()
    if other and not os.environ.get("QC_RUN_REEXEC"):
        say(f"Python {cur[0]}.{cur[1]} không được hỗ trợ, chuyển sang: {' '.join(other)}")
        os.environ["QC_RUN_REEXEC"] = "1"
        sys.exit(subprocess.call(other + [str(ROOT / "run.py")] + sys.argv[1:]))
    die(f"Cần Python 3.10, 3.11 hoặc 3.12 (máy đang dùng {cur[0]}.{cur[1]}).\n"
        "  Tải Python 3.12 tại https://www.python.org/downloads/release/python-3128/\n"
        "  (Windows: chọn 'Windows installer (64-bit)', tick 'Add python.exe to PATH'), rồi chạy lại.")


# ---------------------------------------------------------------- install
def req_fingerprint():
    h = hashlib.sha256((ROOT / "requirements.txt").read_bytes())
    return h.hexdigest()


def ensure_venv_and_deps(reinstall):
    if reinstall and VENV.exists():
        say("Xoá .venv cũ để cài lại...")
        shutil.rmtree(VENV, ignore_errors=True)
    if VPY.exists() and STAMP.exists() and STAMP.read_text().strip() == req_fingerprint():
        step(1, "Thư viện đã cài sẵn, bỏ qua bước cài đặt.")
        return
    if not VPY.exists():
        step(1, "Tạo môi trường ảo .venv ...")
        if run([sys.executable, "-m", "venv", VENV]) != 0 or not VPY.exists():
            die("Không tạo được .venv. Thử cài lại Python (bản đầy đủ từ python.org).")
    step(2, "Cài thư viện (chỉ lần đầu, khoảng 5-15 phút tuỳ mạng, tải ~1 GB). Vui lòng chờ...")
    pip = [VPY, "-m", "pip", "install", "--prefer-binary", "--disable-pip-version-check"]
    run([VPY, "-m", "pip", "install", "-q", "--upgrade", "pip"])
    say("  -> torch + torchvision bản CPU (từ PyTorch CPU index)")
    if run(pip + ["--retries", "2", "torch", "torchvision", "--index-url", TORCH_INDEX]) != 0:
        say("  Không tải được từ PyTorch CPU index, thử lại từ PyPI (Windows: vẫn là bản CPU)...")
        if run(pip + ["torch", "torchvision"]) != 0:
            die("Cài torch thất bại. Kiểm tra mạng rồi chạy lại (các gói đã tải sẽ không tải lại).")
    say("  -> requirements.txt")
    if run(pip + ["-r", ROOT / "requirements.txt"]) != 0:
        die("Cài requirements.txt thất bại. Kiểm tra mạng rồi chạy lại.")
    STAMP.write_text(req_fingerprint())
    say("  Cài đặt xong.")


# ---------------------------------------------------------------- .env + data
def read_env():
    vals = {}
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals


def ensure_env():
    env_file = ROOT / ".env"
    if not env_file.exists():
        shutil.copyfile(ROOT / ".env.example", env_file)
        say(f"  Đã tạo file cấu hình: {env_file}")
    if not read_env().get("GEMINI_API_KEY"):
        say("  Chưa có GEMINI_API_KEY: app vẫn chạy đủ, phần giải thích/chatbot dùng văn bản theo luật.\n"
            f"  Muốn dùng Gemini: mở {env_file}, điền GEMINI_API_KEY=<key của bạn>, rồi chạy lại.")


def db_path():
    d = os.environ.get("DATA_DIR") or read_env().get("DATA_DIR") or ""
    base = Path(d) if d else ROOT / "data"
    if not base.is_absolute():
        base = ROOT / base
    return base / "qc.sqlite3"


def db_is_empty():
    p = db_path()
    if not p.exists():
        return True
    try:
        with sqlite3.connect(p) as c:
            return c.execute("SELECT COUNT(*) FROM inspections").fetchone()[0] == 0
    except sqlite3.Error:
        return True


def demo_images_dir():
    d = os.environ.get("DEMO_IMAGES_DIR") or read_env().get("DEMO_IMAGES_DIR") or ""
    p = Path(d) if d else db_path().parent / "demo_images"
    return p if p.is_absolute() else ROOT / p


def count_demo_images():
    p = demo_images_dir()
    p.mkdir(parents=True, exist_ok=True)
    return sum(1 for f in p.rglob("*") if f.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".webp"})


def ensure_demo_data(force):
    n = count_demo_images()
    if force or db_is_empty():
        src = (f"{n} ảnh pin thật trong {demo_images_dir()}" if n else
               "chưa có ảnh thật trong data/demo_images/ -> dùng ảnh vẽ mô phỏng")
        step(3, f"Khởi tạo dữ liệu vận hành mẫu (8 lô, máy, đơn hàng, BOM; ảnh: {src})...")
        if run([VPY, ROOT / "scripts" / "seed_demo.py", "--reset"]) != 0:
            die("Khởi tạo dữ liệu thất bại (xem lỗi phía trên).")
    else:
        step(3, "Dữ liệu đã có, bỏ qua bước khởi tạo.")


# ---------------------------------------------------------------- server
def port_free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def pick_port(port):
    for p in range(port, port + 20):
        if port_free(p):
            if p != port:
                say(f"  Cổng {port} đang bận, dùng cổng {p}.")
            return p
    die(f"Các cổng {port}-{port + 19} đều bận. Chạy: python run.py --port 9000")


def open_when_ready(url, open_browser, proc):
    for _ in range(300):  # tối đa ~5 phút (máy yếu nạp torch chậm)
        if proc.poll() is not None:
            return
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=2) as r:
                if r.status == 200:
                    break
        except Exception:
            time.sleep(1)
    else:
        return
    say("\n" + "=" * 62)
    say(f"  SẴN SÀNG: {url}")
    say("  Tài khoản: worker / worker123 (Công nhân trạm QC)")
    say("             lead / lead123     (Trưởng QC)")
    say("  Gắn model best.pt: đăng nhập lead -> tab 'Cài đặt' -> chọn file best.pt")
    say("  (chưa có model thì app dùng detector giả lập, có banner cảnh báo)")
    say("  Ảnh demo thật: chép ảnh pin vào data/demo_images/ (xem README mục 'Ảnh demo thật').")
    say("  Sau khi gắn best.pt hoặc thêm ảnh, tạo lại dữ liệu demo (dừng server trước):")
    py = r".venv\Scripts\python" if IS_WIN else ".venv/bin/python"
    say(f"     {py} scripts/seed_demo.py --reset      (hoặc: run.bat --reset-demo / python run.py --reset-demo)")
    say("  DỪNG server: bấm Ctrl+C trong cửa sổ này")
    say("=" * 62 + "\n")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass


def start_server(port, open_browser):
    url = f"http://localhost:{port}"
    step(4, f"Khởi động server tại {url} (lần đầu có thể mất 30-60 giây để nạp model)...")
    proc = subprocess.Popen([str(VPY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                             "--port", str(port)], cwd=ROOT, env=child_env())
    threading.Thread(target=open_when_ready, args=(url, open_browser, proc), daemon=True).start()
    try:
        return proc.wait()
    except KeyboardInterrupt:
        say("\nĐang dừng server...")
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
        say("Đã dừng. Chạy lại bằng run.bat (Windows) hoặc python run.py.")
        return 0


def main():
    ap = argparse.ArgumentParser(description="Chạy Visual QC Agent")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--reinstall", action="store_true")
    ap.add_argument("--reset-demo", action="store_true")
    a = ap.parse_args()
    say("=== Visual QC Agent (MFG-04) ===")
    ensure_python_version()
    say(f"Python {sys.version.split()[0]} OK  |  thư mục: {ROOT}")
    ensure_venv_and_deps(a.reinstall)
    ensure_env()
    ensure_demo_data(a.reset_demo)
    port = pick_port(a.port)
    sys.exit(start_server(port, not a.no_browser))


if __name__ == "__main__":
    main()
