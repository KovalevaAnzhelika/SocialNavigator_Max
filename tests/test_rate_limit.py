import os
import importlib.util
from fastapi.testclient import TestClient


def setup_module(module):
    os.environ["MAX_BOT_TOKEN"] = "testtoken"
    os.environ["RATE_LIMIT_PER_MINUTE"] = "5"


def _client():
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    path = os.path.join(root, "server.py")
    spec = importlib.util.spec_from_file_location("server", path)
    srv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(srv)
    app = srv.app
    return TestClient(app)


def test_rate_limit_429():
    client = _client()
    headers = {"X-MAX-TOKEN": "testtoken"}
    for i in range(6):
        r = client.post("/webhook", json={"user_id": "u_rate", "text": "Привет"}, headers=headers)
    assert r.status_code == 429