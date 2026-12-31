"""Play the room on this computer: python3 serve.py, then open http://127.0.0.1:8791"""
import functools, http.server, pathlib
class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 128
class Files(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-cache"); super().end_headers()
    def log_message(self, *a): pass
Server(("127.0.0.1", 8791), functools.partial(Files, directory=str(pathlib.Path(__file__).parent / "dist"))).serve_forever()
