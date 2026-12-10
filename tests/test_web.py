"""Web版GUIのサーバー（FastAPI）のテスト。完全解析の表は使わない（存在しないパスを渡す）。"""

import time
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from dobutsu.web import create_app  # noqa: E402

HUMAN = {"type": "human"}
GREEDY = {"type": "ai", "kind": "greedy"}


@pytest.fixture()
def client(tmp_path):
    app = create_app(static_dir=None, perfect_path=tmp_path / "none.bin")
    with TestClient(app) as c:
        yield c


def wait_state(client, sid, cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        st = client.get(f"/api/games/{sid}").json()
        if cond(st):
            return st
        time.sleep(0.05)
    raise AssertionError(f"timeout: {st}")


def test_status_and_agents(client):
    assert client.get("/api/status").json()["perfect"] == "missing"
    agents = {a["kind"]: a for a in client.get("/api/agents").json()}
    assert agents["alphabeta"]["available"]
    assert not agents["perfect"]["available"]
    assert agents["alphabeta"]["params"][0]["name"] == "depth"


def test_human_vs_human(client):
    st = client.post("/api/games", json={"sente": HUMAN, "gote": HUMAN}).json()
    sid = st["id"]
    assert st["position"]["sfen"] == "gle/1c1/1C1/ELG b -"
    assert sorted(st["legal_moves"]) == ["B3B2", "B4A3", "B4C3", "C4C3"]
    st = client.post(f"/api/games/{sid}/moves", json={"move": "B3B2"}).json()
    assert st["ply"] == 1 and st["position"]["hands"]["sente"]["C"] == 1
    assert client.post(f"/api/games/{sid}/moves", json={"move": "A1A4"}).status_code == 400
    st = client.post(f"/api/games/{sid}/undo", json={}).json()
    assert st["ply"] == 0


def test_human_vs_ai_and_undo(client):
    st = client.post("/api/games", json={"sente": HUMAN, "gote": GREEDY}).json()
    sid = st["id"]
    client.post(f"/api/games/{sid}/moves", json={"move": "B4C3"})
    st = wait_state(client, sid, lambda s: s["ply"] == 2 and not s["thinking"])
    assert st["ai_info"][0] is None and st["ai_info"][1] is not None
    # AI の手番に人が指そうとすると 409（ここでは人の手番なので、手番を変えて確認はしない）
    st = client.post(f"/api/games/{sid}/undo", json={}).json()
    assert st["ply"] == 0  # 人の手番まで戻る


def test_ai_vs_ai_plays_to_the_end(client):
    st = client.post("/api/games", json={"sente": GREEDY, "gote": {"type": "ai", "kind": "random", "params": {"seed": 1}},
                                         "ai_delay": 0}).json()
    st = wait_state(client, st["id"], lambda s: s["result"] != "ongoing", timeout=30)
    assert st["result"] in ("sente_win", "gote_win")


def test_analysis_without_table(client):
    sid = client.post("/api/games", json={"sente": HUMAN, "gote": HUMAN}).json()["id"]
    a = client.get(f"/api/games/{sid}/analysis", params={"depth": 4}).json()
    assert not a["perfect_available"]
    assert len(a["moves"]) == 4 and any(m["best"] for m in a["moves"])
    assert client.get(f"/api/games/{sid}/review").json()["available"] is False


def test_perfect_needs_table(client):
    r = client.post("/api/games", json={"sente": HUMAN, "gote": {"type": "ai", "kind": "perfect"}})
    assert r.status_code == 400


def test_websocket_receives_state(client):
    sid = client.post("/api/games", json={"sente": HUMAN, "gote": HUMAN}).json()["id"]
    with client.websocket_connect(f"/ws/games/{sid}") as ws:
        assert ws.receive_json()["state"]["ply"] == 0
        client.post(f"/api/games/{sid}/moves", json={"move": "B3B2"})
        assert ws.receive_json()["state"]["ply"] == 1


@pytest.mark.skipif(not (Path(__file__).resolve().parents[1] / "data" / "perfect.bin").exists(),
                    reason="完全解析の表がない")
def test_with_perfect_table():
    with TestClient(create_app(static_dir=None)) as c:
        wait = time.time() + 30
        while c.get("/api/status").json()["perfect"] != "ready" and time.time() < wait:
            time.sleep(0.2)
        sid = c.post("/api/games", json={"sente": HUMAN, "gote": HUMAN}).json()["id"]
        a = c.get(f"/api/games/{sid}/analysis", params={"depth": 2}).json()
        assert a["position"]["outcome"] == "loss" and a["position"]["distance"] == 78
        c.post(f"/api/games/{sid}/moves", json={"move": "B3B2"})
        rv = c.get(f"/api/games/{sid}/review").json()
        assert rv["points"][0] == {"ply": 0, "outcome": "loss", "distance": 78}
