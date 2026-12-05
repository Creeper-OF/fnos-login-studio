import importlib.util
import os
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class GatewayTest(unittest.TestCase):
    def test_unix_socket_serves_under_application_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, FNOS_STUDIO_BASE=str(ROOT), FNOS_STUDIO_PUBLIC=tmp,
                       FNOS_STUDIO_SOCKET=tmp+'/app.sock', FNOS_STUDIO_TEST_PASSWORD='test')
            process = subprocess.Popen(['python3', str(ROOT/'server.py')], env=env,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                for _ in range(100):
                    if process.poll() is not None: self.fail('server exited before opening socket')
                    if os.path.exists(tmp+'/app.sock'):
                        client = socket.socket(socket.AF_UNIX)
                        try:
                            client.connect(tmp+'/app.sock')
                            break
                        except ConnectionRefusedError:
                            client.close()
                    time.sleep(.05)
                client.sendall(b'GET /app/loginappearance/ HTTP/1.0\r\nHost: example.test\r\n\r\n')
                response=b''
                while chunk := client.recv(8192): response += chunk
                client.close()
                self.assertIn(b'HTTP/1.0 200', response)
                self.assertIn(b'\xe7\x99\xbb\xe5\xbd\x95\xe9\xa1\xb5\xe5\xa4\x96\xe8\xa7\x82', response)
                self.assertIn(b'/app/loginappearance/', response)
            finally:
                process.terminate(); process.wait(timeout=5)

class OriginTest(unittest.TestCase):
    def test_gateway_accepts_same_origin_when_host_loses_port(self):
        from unittest.mock import patch
        import server
        h=server.Handler.__new__(server.Handler)
        h.headers={'Origin':'https://nas.example:5667','Host':'nas.example','Sec-Fetch-Site':'same-origin'}
        with patch.dict(os.environ,{'FNOS_STUDIO_SOCKET':'/tmp/test.sock'}):
            self.assertTrue(h.same_origin())
    def test_gateway_rejects_cross_origin_on_same_host(self):
        from unittest.mock import patch
        import server
        h=server.Handler.__new__(server.Handler)
        h.headers={'Origin':'https://nas.example:9999','Host':'nas.example','Sec-Fetch-Site':'same-site'}
        with patch.dict(os.environ,{'FNOS_STUDIO_SOCKET':'/tmp/test.sock'}):
            self.assertFalse(h.same_origin())

class DesktopIdentityTest(unittest.TestCase):
    def test_admin_gateway_identity_can_manage_without_a_second_login(self):
        from unittest.mock import patch
        import server
        h=server.Handler.__new__(server.Handler)
        h.headers={'X-Trim-Userid':'1000','X-Trim-Isadmin':'true'}
        with patch.dict(os.environ,{'FNOS_STUDIO_SOCKET':'/tmp/test.sock'}):
            self.assertTrue(h.authed())
    def test_non_admin_gateway_identity_is_rejected(self):
        from unittest.mock import patch
        import server
        h=server.Handler.__new__(server.Handler)
        h.headers={'X-Trim-Userid':'1001','X-Trim-Isadmin':'false'}
        with patch.dict(os.environ,{'FNOS_STUDIO_SOCKET':'/tmp/test.sock'}):
            self.assertFalse(h.authed())
