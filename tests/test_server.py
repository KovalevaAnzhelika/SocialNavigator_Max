import os
import importlib.util
from fastapi.testclient import TestClient


def setup_module(module):
    os.environ["MAX_BOT_TOKEN"] = "testtoken"


def _client():
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    path = os.path.join(root, "server.py")
    spec = importlib.util.spec_from_file_location("server", path)
    srv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(srv)
    app = srv.app
    return TestClient(app)


def test_full_dialog_flow():
    client = _client()
    headers = {"X-MAX-TOKEN": "testtoken"}

    r = client.post("/webhook", json={"user_id": "u1", "text": "Привет"}, headers=headers)
    assert r.status_code == 200
    assert "Продолжить" in r.json()["reply"]

    r = client.post("/webhook", json={"user_id": "u1", "text": "Да"}, headers=headers)
    assert "Укажите ваш регион" in r.json()["reply"]

    r = client.post("/webhook", json={"user_id": "u1", "text": "Кировская область"}, headers=headers)
    assert "Укажите возрастную группу" in r.json()["reply"]

    r = client.post("/webhook", json={"user_id": "u1", "text": "18-35"}, headers=headers)
    assert "инвалидность".lower() in r.json()["reply"].lower()

    r = client.post("/webhook", json={"user_id": "u1", "text": "Нет"}, headers=headers)
    assert "Статус по детям" in r.json()["reply"]

    r = client.post("/webhook", json={"user_id": "u1", "text": "Нет детей"}, headers=headers)
    assert "малоимущим" in r.json()["reply"].lower()

    r = client.post("/webhook", json={"user_id": "u1", "text": "Не знаю"}, headers=headers)
    assert "жизненную ситуацию" in r.json()["reply"].lower()

    r = client.post("/webhook", json={"user_id": "u1", "text": "Безработица"}, headers=headers)
    assert "способ связи" in r.json()["reply"].lower()

    r = client.post("/webhook", json={"user_id": "u1", "text": "user@example.com"}, headers=headers)
    j = r.json()
    assert j["done"] is True
    assert "Шаблон обращения" in j["reply"]
