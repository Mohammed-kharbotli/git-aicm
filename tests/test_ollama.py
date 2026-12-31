import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from aicm.backends.ollama import _urlopen


@pytest.fixture
def proxy():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", requests
    server.shutdown()
    server.server_close()


def test_only_remote_requests_use_the_proxy(proxy, monkeypatch):
    url, requests = proxy
    for name in ("no_proxy", "NO_PROXY", "HTTP_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("http_proxy", url)
    _urlopen("http://gpu.invalid/api/tags", timeout=5).close()
    assert requests == ["http://gpu.invalid/api/tags"]
    # Reaches the server directly, so the path is not an absolute URL
    _urlopen(f"{url}/api/tags", timeout=5).close()
    assert requests[1:] == ["/api/tags"]
