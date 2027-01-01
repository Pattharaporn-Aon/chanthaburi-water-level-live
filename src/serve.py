"""Show the page on this computer only: fetch from ThaiWater and forecast now and every 10 minutes, and serve it at 127.0.0.1."""
import os
import subprocess
import sys
import tempfile
import threading
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8770
ADDRESS = f"http://127.0.0.1:{PORT}/site/"


def use_mac_certificates():
    """Python on a Mac may not know the certificates that the system trusts. Hand them over; checking stays on."""
    if sys.platform != "darwin" or "SSL_CERT_FILE" in os.environ:
        return
    pem = subprocess.run(["security", "find-certificate", "-a", "-p", "/System/Library/Keychains/SystemRootCertificates.keychain",
                          "/Library/Keychains/System.keychain"], capture_output=True).stdout
    if pem:
        with tempfile.NamedTemporaryFile(suffix=".pem", delete=False) as f:
            f.write(pem)
        os.environ["SSL_CERT_FILE"] = f.name


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            self.send_response(302)
            self.send_header("Location", "/site/")
            self.end_headers()
        else:
            super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


def keep_fetching(stop):
    while True:
        for script in ("fetch.py", "forecast.py"):   # the page still works if the forecast fails
            subprocess.run([sys.executable, str(ROOT / "src" / script)])
        if stop.wait(600):
            return


def main():
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), partial(Handler, directory=str(ROOT)))
    except OSError:
        print(f"Already running, or port {PORT} is in use: {ADDRESS}")
        webbrowser.open(ADDRESS)
        return
    use_mac_certificates()
    threading.Thread(target=keep_fetching, args=(threading.Event(),), daemon=True).start()
    print(f"Open {ADDRESS}   (press Control-C to stop)", flush=True)
    if "--no-browser" not in sys.argv:
        webbrowser.open(ADDRESS)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
