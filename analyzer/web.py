"""분석기를 브라우저에서 쓰는 로컬 웹 서버 (이 컴퓨터에서만 접속됨).

    python analyzer/web.py            # 서버를 켜고 브라우저를 연다
"""
import argparse
import json
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyze as core  # noqa: E402
import view  # noqa: E402

WEB = HERE / "web"
STATIC = {  # 이 목록의 파일만 내보낸다
    "/": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/backend.js": ("backend.js", "text/javascript"),
    "/logo.svg": ("logo.svg", "image/svg+xml"),
}
LOCK = threading.Lock()


class Server(ThreadingHTTPServer):
    allow_reuse_address = sys.platform != "win32"  # Windows 에서는 같은 포트가 겹쳐 열린다


def listen(first):
    for port in range(first, first + 10):
        try:
            return Server(("127.0.0.1", port), Handler)
        except OSError:
            continue
    sys.exit(f"{first}~{first + 9} 포트가 모두 사용 중입니다.")


class Handler(BaseHTTPRequestHandler):
    def send(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return self.send(403, b"forbidden", "text/plain")
        url = urlparse(self.path)
        if url.path == "/api":
            word = parse_qs(url.query).get("word", [""])[0]
            with LOCK:
                data = view.respond(word)
            return self.send(200, json.dumps(data, ensure_ascii=False).encode(), "application/json")
        if url.path in STATIC:
            name, content_type = STATIC[url.path]
            return self.send(200, (WEB / name).read_bytes(), content_type)
        return self.send(404, b"not found", "text/plain")

    def log_message(self, *args):
        pass  # 입력한 단어를 콘솔에 남기지 않는다


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    if not core.DB.exists():
        sys.exit("먼저 DB를 만들어 주세요:  python analyzer/build_db.py")
    server = listen(args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"{url}  (끝내려면 이 창을 닫으세요)", flush=True)
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
