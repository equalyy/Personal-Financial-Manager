import errno
import socket
import sys
import unittest
from threading import Thread
from urllib.request import urlopen

from run import HOST, PREFERRED_PORT, create_server


class ServerTests(unittest.TestCase):
    def test_prefers_requested_free_port(self):
        # Ask the OS for a suitable port, then close the probe before binding it.
        with socket.socket() as probe:
            probe.bind((HOST, 0))
            port = probe.getsockname()[1]
        with create_server(self.hello, port) as server:
            self.assertEqual(server.server_address, (HOST, port))

    def test_http_request_when_port_5000_is_occupied(self):
        with socket.socket() as other_service:
            if sys.platform == "win32":
                other_service.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                other_service.bind((HOST, PREFERRED_PORT))
            except OSError as error:
                if error.errno != errno.EADDRINUSE and getattr(error, "winerror", None) not in (10013, 10048):
                    raise
                # A listener outside this test already occupies the preferred port.
            else:
                other_service.listen()
            with create_server(self.hello) as server:
                host, port = server.server_address
                self.assertEqual(host, HOST)
                self.assertNotEqual(port, PREFERRED_PORT)
                thread = Thread(target=server.serve_forever)
                thread.start()
                try:
                    with urlopen(f"http://{host}:{port}/", timeout=5) as response:
                        self.assertEqual(response.status, 200)
                        self.assertEqual(response.read(), b"OK")
                finally:
                    server.shutdown()
                    thread.join()

    @staticmethod
    def hello(_environment, start_response):
        start_response("200 OK", [("Content-Type", "text/plain")])
        return [b"OK"]


if __name__ == "__main__":
    unittest.main()
