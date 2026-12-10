"""Run the real Runa stage and VRM in a private headless Chrome session.

Run with python3 outputs/runa/tests/render_smoke.py. Set RUNA_CHROME to an
alternate Chrome or Chromium executable.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

TESTS = Path(__file__).resolve().parent
APP = TESTS.parent


def run_smoke():
    chrome = os.environ.get("RUNA_CHROME") or next(
        (path for name in ("google-chrome", "chromium", "chromium-browser")
         if (path := shutil.which(name))), None,
    )
    if not chrome:
        raise RuntimeError("Install Chrome or Chromium, or set RUNA_CHROME.")
    page = (APP / "index.html").read_bytes()
    marker = b'<script src="stage.js"></script>'
    test_page = page.replace(marker, b'<script src="tests/render_smoke.js"></script>' + marker)
    if test_page == page:
        raise RuntimeError("Could not attach the smoke harness to the stage.")
    # Keep a real framebuffer at a modest size even when Chrome enforces a
    # larger outer window. GPU emulation otherwise dominates the smoke test.
    host_page = b'<!doctype html><title>Runa test</title><iframe src="/smoke-stage" width="192" height="256"></iframe>'
    done = threading.Event()
    outcome = {}

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(APP), **kwargs)

        def do_GET(self):
            content = {"/": host_page, "/smoke-stage": test_page}.get(self.path)
            if content is None:
                return super().do_GET()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_POST(self):
            if self.path != "/render-smoke":
                return self.send_error(404)
            length = int(self.headers["Content-Length"])
            outcome.update(json.loads(self.rfile.read(length)))
            self.send_response(204)
            self.end_headers()
            done.set()

        def log_message(self, *_):
            pass

    with tempfile.TemporaryDirectory(prefix="runa-render-test-") as directory, \
         ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        log_path = Path(directory) / "chrome.log"
        with log_path.open("w") as log:
            process = subprocess.Popen([
                chrome, "--headless", "--no-first-run", "--disable-background-networking",
                "--enable-logging=stderr",
                "--enable-unsafe-swiftshader", "--use-angle=swiftshader", "--window-size=540,680",
                "--user-data-dir=" + directory, f"http://127.0.0.1:{server.server_port}",
            ], stdout=subprocess.DEVNULL, stderr=log)
            try:
                deadline = time.monotonic() + 90
                while not done.wait(.1):
                    if process.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError(f"No browser test result. Chrome log:\n{log_path.read_text()[-2500:]}")
            finally:
                process.terminate()
                try:
                    process.wait(5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                server.shutdown()

    if "error" in outcome:
        raise RuntimeError(outcome["error"])
    print(f"Rendered {outcome['frames']} frames through {outcome['modes']} motion states in both directions.")
    print("Verified walk and jump joint motion, retained workstation during speech, and render error reporting.")


if __name__ == "__main__":
    run_smoke()
