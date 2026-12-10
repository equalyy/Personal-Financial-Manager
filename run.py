import argparse
import errno
import socket
import sys
import webbrowser
from socketserver import ThreadingMixIn
from threading import Timer
from wsgiref.simple_server import WSGIServer, make_server

from app import create_app

HOST = "127.0.0.1"
PREFERRED_PORT = 5000


class LocalServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True
    # Winsock forbids combining address reuse with an exclusive bind.
    allow_reuse_address = sys.platform != "win32"
    allow_reuse_port = False

    def server_bind(self):
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def create_server(app, preferred_port=PREFERRED_PORT):
    try:
        return make_server(HOST, preferred_port, app, server_class=LocalServer)
    except OSError as error:
        # Windows can report access denied when the current listener uses an exclusive bind.
        conflict = error.errno == errno.EADDRINUSE or (
            sys.platform == "win32" and getattr(error, "winerror", None) in (10013, 10048)
        )
        if not conflict:
            raise
        return make_server(HOST, 0, app, server_class=LocalServer)


def main():
    parser = argparse.ArgumentParser(description="Personal Financial Manager")
    parser.add_argument("--no-browser", action="store_true", help="Do not open the browser on startup")
    args = parser.parse_args()
    with create_server(create_app()) as server:
        url = f"http://{HOST}:{server.server_port}/"
        print(f"Personal Financial Manager: {url}", flush=True)
        print("Press Ctrl+C to stop the server.", flush=True)
        if not args.no_browser:
            browser = Timer(0.25, webbrowser.open, args=(url,))
            browser.daemon = True
            browser.start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
