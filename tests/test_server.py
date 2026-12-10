import errno
import os
import re
import socket
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from time import monotonic, sleep
from urllib.request import urlopen

from run import HOST, PREFERRED_PORT, create_server


@contextmanager
def occupy_preferred_port():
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
        yield


class ServerTests(unittest.TestCase):
    def test_prefers_requested_free_port(self):
        # Ask the OS for a suitable port, then close the probe before binding it.
        with socket.socket() as probe:
            probe.bind((HOST, 0))
            port = probe.getsockname()[1]
        with create_server(self.hello, port) as server:
            self.assertEqual(server.server_address, (HOST, port))

    def test_http_request_when_port_5000_is_occupied(self):
        with occupy_preferred_port(), create_server(self.hello) as server:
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

    @unittest.skipUnless(
        os.environ.get("TEST_NATIVE_LAUNCHER") == "1",
        "Set TEST_NATIVE_LAUNCHER=1 to test the setup script",
    )
    def test_native_launcher_serves_examples_on_fallback_port(self):
        windows = sys.platform == "win32"
        command = (
            ["cmd.exe", "/d", "/c", "start.bat", "--no-browser"]
            if windows else ["./start.command", "--no-browser"]
        )
        project = Path(__file__).resolve().parents[1]
        with occupy_preferred_port(), tempfile.TemporaryDirectory(prefix="finance test ") as directory:
            log = Path(directory) / "server.log"
            environment = {
                **os.environ,
                "FINANCE_DATABASE": str(Path(directory) / "finance.sqlite3"),
                "FINANCE_LOAD_EXAMPLES": "1",
            }
            with log.open("wb") as output, subprocess.Popen(
                command, cwd=project, env=environment, stdout=output, stderr=subprocess.STDOUT,
            ) as process:
                try:
                    deadline = monotonic() + 120
                    while monotonic() < deadline:
                        match = re.search(
                            rb"Personal Financial Manager: http://127\.0\.0\.1:(\d+)/",
                            log.read_bytes(),
                        )
                        if match:
                            port = int(match.group(1))
                            self.assertNotEqual(port, PREFERRED_PORT)
                            with urlopen(f"http://{HOST}:{port}/", timeout=5) as response:
                                self.assertIn("Учебные данные", response.read().decode("utf-8"))
                            return
                        if process.poll() is not None:
                            break
                        sleep(0.2)
                    self.fail(log.read_text(encoding="utf-8", errors="replace"))
                finally:
                    if process.poll() is None:
                        if windows:
                            subprocess.run(
                                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
                            )
                        if process.poll() is None:
                            process.terminate()

    @staticmethod
    def hello(_environment, start_response):
        start_response("200 OK", [("Content-Type", "text/plain")])
        return [b"OK"]


if __name__ == "__main__":
    unittest.main()
