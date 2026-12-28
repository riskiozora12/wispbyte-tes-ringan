import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timezone

PORT = int(os.environ.get("PORT") or os.environ.get("SERVER_PORT") or 9736)

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = f"tes-ringan hidup via-github {datetime.now(timezone.utc).isoformat()}".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        print("GET", self.path, flush=True)
    def log_message(self, *a):
        pass

print(f"tes-ringan start port={PORT}", flush=True)
HTTPServer(("0.0.0.0", PORT), H).serve_forever()
