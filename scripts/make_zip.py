"""Package the whole project into ONE zip next to the project folder: ../visual-qc-app.zip

Excludes: .env and key files, __pycache__, *.pyc, .venv/venv, .git, data/ (SQLite, inspected images, inbox,
raw datasets; only data/demo_images/README.txt is kept, photos need --with-demo-images), files > 50 MB, models/*.pt (unless --with-model). Scans every file for API-key-like strings
(AIza..., the real GEMINI_API_KEY value) and refuses to build the zip if one is found.

  python scripts/make_zip.py [--with-model] [--with-demo-images] [--out PATH]
"""
import argparse, os, re, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX = 50 * 1024 * 1024
SKIP_DIRS = {"runs", "__pycache__", ".venv", "venv", ".git", "data", ".pytest_cache", "node_modules", ".idea", ".vscode"}
SKIP_FILES = {".env"}
SKIP_SUFFIX = {".pyc", ".pyo", ".zip", ".sqlite3", ".db"}
KEY_RE = re.compile(rb"AIza[0-9A-Za-z_\-]{30,}")


def secret_values():
    vals = []
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(errors="ignore").splitlines():
            if "=" in line and "KEY" in line.split("=", 1)[0].upper():
                v = line.split("=", 1)[1].strip().strip('"').strip("'")
                if len(v) >= 12:
                    vals.append(v.encode())
    v = os.getenv("GEMINI_API_KEY", "")
    if len(v) >= 12:
        vals.append(v.encode())
    return vals


def collect(with_model: bool, with_demo_images: bool = False):
    files = []
    for p in sorted(ROOT.rglob("*")):
        rel = p.relative_to(ROOT)
        if rel.parts[:2] == ("data", "demo_images") and p.is_file() and "__pycache__" not in rel.parts:
            if p.name == "README.txt" and len(rel.parts) == 3 or with_demo_images and p.stat().st_size <= MAX:
                files.append((p, rel))
            continue
        if any(part in SKIP_DIRS for part in rel.parts[:-1]) or not p.is_file():
            continue
        if rel.parts[0] in SKIP_DIRS or p.name in SKIP_FILES or p.name.startswith(".env.") and p.name != ".env.example":
            continue
        if p.suffix in SKIP_SUFFIX or p.stat().st_size > MAX:
            continue
        if rel.parts[0] == "models" and p.suffix in (".pt", ".onnx") and not with_model:
            continue
        files.append((p, rel))
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-model", action="store_true")
    ap.add_argument("--with-demo-images", action="store_true", help="đóng cả ảnh trong data/demo_images/")
    ap.add_argument("--out", default=str(ROOT.parent / "visual-qc-app.zip"))
    a = ap.parse_args()
    files = collect(a.with_model, a.with_demo_images)
    secrets = secret_values()
    leaks = []
    for p, rel in files:
        b = p.read_bytes()
        if KEY_RE.search(b) or any(s in b for s in secrets):
            leaks.append(str(rel))
    if leaks:
        print("LỖI: phát hiện chuỗi giống API key, KHÔNG tạo zip:", *leaks, sep="\n  ")
        sys.exit(1)
    out = Path(a.out)
    tmp = out.with_suffix(".zip.part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for p, rel in files:
            z.write(p, Path("visual-qc-app") / rel)
    os.replace(tmp, out)
    total = sum(p.stat().st_size for p, _ in files)
    for _, rel in files:
        print("  ", rel)
    print(f"{len(files)} file, {total / 1024:.0f} KB trước nén, zip {out.stat().st_size / 1024:.0f} KB -> {out}")


if __name__ == "__main__":
    main()
