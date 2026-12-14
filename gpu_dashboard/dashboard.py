"""Local dashboard. Worker controls stay in their own Llama GUI origin."""
import json
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent


def memory(workers, vulkan):
    values = {}
    if any(uid.startswith("GPU-") for _, uid, *_ in workers):
        try:
            rows = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=uuid,memory.used,memory.total", "--format=csv,noheader,nounits"],
                text=True, timeout=5)
            for line in rows.splitlines():
                uid, used, total = line.split(",")
                values[uid.strip()] = [int(used), int(total)]
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
    if any(uid == "Arc-A750" for _, uid, *_ in workers):
        try:
            devices = subprocess.check_output(
                [str(vulkan / "llama-server.exe"), "--list-devices"], cwd=vulkan,
                stderr=subprocess.STDOUT, text=True, errors="replace", timeout=7)
            match = re.search(r"Vulkan\d+:.*?Intel.*?Arc.*?\bA750\b.*?(\d+) MiB,\s*(\d+) MiB free", devices, re.I)
            if match:
                total, free = map(int, match.groups())
                values["Arc-A750"] = [max(0, total - free), total]
        except (OSError, subprocess.SubprocessError):
            pass
    return [values.get(w[1]) for w in workers]


class Dashboard:
    def __init__(self, token):
        self.path = "/" + token + "/"
        self.done = threading.Event()
        self.samples = []
        self.entries = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.headers.get("Host") != outer.origin.split("//")[1]:
                    return self.send_error(403)
                routes = {"": "dashboard.html", "dashboard.js": "dashboard.js"}
                if not self.path.startswith(outer.path):
                    return self.send_error(404)
                route = self.path[len(outer.path):]
                if route in routes:
                    data = (HERE / routes[route]).read_bytes()
                    mime = "text/html" if not route else "application/javascript"
                elif route in ("workers", "memory"):
                    data = json.dumps(outer.entries if route == "workers" else outer.samples).encode()
                    mime = "application/json"
                else:
                    return self.send_error(404)
                self.send_response(200)
                self.send_header("Content-Type", mime + "; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; frame-src http://127.0.0.1:*; frame-ancestors 'none'; base-uri 'none'")
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.origin = "http://127.0.0.1:" + str(self.server.server_port)
        self.url = self.origin + self.path

    def start(self, workers, urls, vulkan):
        self.entries = [dict(name=w[2], api=w[4], url=url, backend="Vulkan" if w[1]=="Arc-A750" else "CUDA")
                        for w, url in zip(workers, urls)]
        def sample():
            while not self.done.is_set():
                self.samples = memory(workers, vulkan)
                self.done.wait(6)
        threading.Thread(target=sample, daemon=True).start()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.done.set()
        if self.entries:
            self.server.shutdown()
        self.server.server_close()
