from __future__ import annotations

import asyncio
import importlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def run(app_path: str, host: str = "127.0.0.1", port: int = 8000, reload: bool = False):
    del reload
    module_name, app_name = app_path.split(":", 1)
    module = importlib.import_module(module_name)
    app = getattr(module, app_name)

    loop = asyncio.new_event_loop()

    def _loop_worker() -> None:
        asyncio.set_event_loop(loop)
        loop.run_until_complete(app.run_startup())
        loop.run_forever()

    t = threading.Thread(target=_loop_worker, daemon=True)
    t.start()

    class Handler(BaseHTTPRequestHandler):
        def _handle(self, method: str):
            length = int(self.headers.get("content-length", "0"))
            body = self.rfile.read(length) if length else b""
            fut = asyncio.run_coroutine_threadsafe(app.handle_http(method, self.path, body), loop)
            status, headers, payload = fut.result()
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

        def do_PUT(self):
            self._handle("PUT")

        def log_message(self, format, *args):
            return

    server = ThreadingHTTPServer((host, port), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        loop.call_soon_threadsafe(loop.stop)
