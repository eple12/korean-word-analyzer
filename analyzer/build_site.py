"""GitHub Pages 에 올릴 정적 사이트를 docs/ 에 만든다.  python analyzer/build_site.py"""
import gzip
import hashlib
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "docs"
DB = HERE / "stdict.db"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if not DB.exists():
        sys.exit("먼저 DB를 만들어 주세요:  python analyzer/build_db.py")
    (OUT / "py").mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "style.css", "app.js", "logo.svg"):
        shutil.copyfile(HERE / "web" / name, OUT / name)
    for name in ("analyze.py", "view.py"):
        shutil.copyfile(HERE / name, OUT / "py" / name)
    packed = gzip.compress(DB.read_bytes(), 9, mtime=0)
    (OUT / "stdict.db.gz").write_bytes(packed)

    digest = hashlib.sha256(packed)
    for name in ("analyze.py", "view.py"):
        digest.update((HERE / name).read_bytes())
    version = digest.hexdigest()[:12]
    shutil.copyfile(HERE / "web_static" / "backend.js", OUT / "backend.js")
    worker = (HERE / "web_static" / "worker.js").read_text(encoding="utf-8")
    worker = worker.replace("__VERSION__", version).replace("__DB_BYTES__", str(len(packed)))
    (OUT / "worker.js").write_text(worker, encoding="utf-8", newline="\n")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")
    print(f"docs/ 생성 완료 (사전 {len(packed) / 1e6:.1f}MB, 판 {version})")


if __name__ == "__main__":
    main()
