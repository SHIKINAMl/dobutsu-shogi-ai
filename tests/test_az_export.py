"""学習したネットの書き出し（rl/export.py）と、C++ の推論（core/include/rl/net.hpp）のテスト。

PyTorch で作ったネットと、書き出した重みを C++ で読んだネットが、同じ入力に同じ出力を返すことを確かめる。
リポジトリに置いた学習済みの重み（models/alphazero_dobutsu.bin）で、AI が指せることも確かめる（こちらは PyTorch 不要）。
"""

import random

import pytest

from dobutsu import Game, _core
from dobutsu.agents import AGENT_SPECS, create_agent
from dobutsu.agents.alphazero import MODEL_PATH


def random_positions(n, seed=0):
    r = random.Random(seed)
    out = []
    for _ in range(n):
        g = Game()
        for _ in range(r.randint(0, 30)):
            if g.is_over:
                break
            g.play(r.choice(g.position.legal_moves()))
        if not g.is_over:
            out.append(g)
    return out


# ---------- PyTorch と C++ の一致（PyTorch が必要） ----------


@pytest.fixture(scope="module")
def torch_net():
    torch = pytest.importorskip("torch")
    from dobutsu.rl.net import NetConfig, PolicyValueNet

    torch.manual_seed(0)
    net = PolicyValueNet(NetConfig(channels=16, blocks=2, policy_channels=8, value_hidden=16))
    # BatchNorm の統計を初期値（平均0・分散1）から動かして、畳み込みへの吸収を確かめられるようにする
    for m in net.modules():
        if isinstance(m, torch.nn.BatchNorm2d):
            m.running_mean.uniform_(-0.5, 0.5)
            m.running_var.uniform_(0.5, 2.0)
            m.weight.data.uniform_(0.5, 1.5)
            m.bias.data.uniform_(-0.3, 0.3)
    return net.eval()


def _obs(games):
    import numpy as np

    return np.stack([_core.encode_planes(g.position) for g in games]).astype(np.float32)


def test_cpp_net_matches_torch_float32(torch_net):
    import numpy as np
    import torch

    from dobutsu.rl.export import to_bytes

    obs = _obs(random_positions(64))
    with torch.no_grad():
        tl, tv = (t.numpy() for t in torch_net(torch.from_numpy(obs)))
    cl, cv = _core.AZNet(to_bytes(torch_net, "float32")).forward(obs)
    assert np.abs(cl - tl).max() < 1e-4
    assert np.abs(cv - tv).max() < 1e-5


def test_cpp_net_float16_close(torch_net):
    import numpy as np
    import torch

    from dobutsu.rl.export import to_bytes

    obs = _obs(random_positions(64, seed=1))
    with torch.no_grad():
        tl, tv = (t.numpy() for t in torch_net(torch.from_numpy(obs)))
    data = to_bytes(torch_net, "float16")
    assert len(data) < len(to_bytes(torch_net, "float32"))
    cl, cv = _core.AZNet(data).forward(obs)
    assert np.abs(cl - tl).max() < 0.05
    assert np.abs(cv - tv).max() < 0.01


def test_bad_weight_file_is_rejected():
    with pytest.raises(Exception):
        _core.AZNet(b"nope")
    with pytest.raises(Exception):
        _core.AZNet(b"DAZ1" + b"\x00" * 10)


# ---------- リポジトリの学習済みの重み ----------

needs_model = pytest.mark.skipif(not MODEL_PATH.is_file(), reason="models/alphazero_dobutsu.bin がない")


@needs_model
def test_shipped_model_loads():
    net = _core.AZNet(MODEL_PATH.read_bytes())
    assert net.game == "dobutsu"
    assert net.num_actions == 180


@needs_model
def test_one_simulation_picks_policy_argmax():
    """読む回数が1なら、合法手のうちネットの方策がいちばん高い手を選ぶ。"""
    np = pytest.importorskip("numpy")
    from dobutsu.rl.encoding import get_spec, move_to_action

    spec = get_spec("dobutsu")

    net = _core.AZNet(MODEL_PATH.read_bytes())
    for g in random_positions(30, seed=2):
        logits, _ = net.forward(_obs([g]))
        legal = g.position.legal_moves()
        actions = {m: move_to_action(spec, g.position, m) for m in legal}
        best = max(legal, key=lambda m: logits[0, actions[m]])
        r = _core.az_search(net, g.position, list(g.keys), 1, 0)
        assert r["move"] == best
        assert r["visits"] == 1
        assert np.isfinite(r["q"])


@needs_model
def test_alphazero_agent_plays_a_game():
    assert any(s.kind == "alphazero" for s in AGENT_SPECS)
    a = create_agent("alphazero", simulations=16)
    b = create_agent("greedy")
    g = Game()
    while not g.is_over and g.ply < 60:
        ai = a if g.ply % 2 == 0 else b
        m = ai.select_move(g)
        assert m in g.position.legal_moves()
        g.play(m)
    assert a.last_info.nodes == 16
