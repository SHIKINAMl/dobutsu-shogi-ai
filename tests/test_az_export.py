"""学習したネットの書き出し（rl/export.py）と、C++ の推論（core/include/rl/net.hpp）のテスト。

PyTorch で作ったネットと、書き出した重みを C++ で読んだネットが、同じ入力に同じ出力を返すことを確かめる（動物将棋・京都将棋）。
リポジトリに置いた学習済みの重み（models/alphazero_<game>.bin）で、AI が指せることも確かめる（こちらは PyTorch 不要）。
"""

import random

import pytest

from dobutsu import Game, _core
from dobutsu import kyoto as ky
from dobutsu.agents import AGENT_SPECS, create_agent
from dobutsu.agents.alphazero import model_path
from dobutsu.kyoto import agents as ky_agents

GAMES = ["dobutsu", "kyoto"]
GAME_CLS = {"dobutsu": Game, "kyoto": ky.Game}
CORE = {"dobutsu": _core, "kyoto": _core.kyoto}


def random_positions(game, n, seed=0):
    r = random.Random(seed)
    out = []
    for _ in range(n):
        g = GAME_CLS[game]()
        for _ in range(r.randint(0, 30)):
            if g.is_over:
                break
            g.play(r.choice(g.position.legal_moves()))
        if not g.is_over:
            out.append(g)
    return out


def _obs(game, games):
    import numpy as np

    return np.stack([CORE[game].encode_planes(g.position) for g in games]).astype(np.float32)


def _policy_argmax(game, net, g):
    """合法手のうち、ネットの方策がいちばん高い手。"""
    from dobutsu.rl.encoding import get_spec, move_to_action

    spec = get_spec(game)
    logits, _ = net.forward(_obs(game, [g]))
    legal = g.position.legal_moves()
    return max(legal, key=lambda m: logits[0, move_to_action(spec, g.position, m)])


# ---------- PyTorch と C++ の一致（PyTorch が必要） ----------


@pytest.fixture(scope="module", params=GAMES)
def torch_net(request):
    torch = pytest.importorskip("torch")
    from dobutsu.rl.net import NetConfig, PolicyValueNet

    torch.manual_seed(0)
    net = PolicyValueNet(NetConfig(game=request.param, channels=16, blocks=2, policy_channels=8, value_hidden=16))
    # BatchNorm の統計を初期値（平均0・分散1）から動かして、畳み込みへの吸収を確かめられるようにする
    for m in net.modules():
        if isinstance(m, torch.nn.BatchNorm2d):
            m.running_mean.uniform_(-0.5, 0.5)
            m.running_var.uniform_(0.5, 2.0)
            m.weight.data.uniform_(0.5, 1.5)
            m.bias.data.uniform_(-0.3, 0.3)
    return request.param, net.eval()


def test_cpp_net_matches_torch_float32(torch_net):
    import numpy as np
    import torch

    from dobutsu.rl.export import to_bytes

    game, net = torch_net
    obs = _obs(game, random_positions(game, 64))
    with torch.no_grad():
        tl, tv = (t.numpy() for t in net(torch.from_numpy(obs)))
    cn = _core.AZNet(to_bytes(net, "float32"))
    assert cn.game == game
    cl, cv = cn.forward(obs)
    assert np.abs(cl - tl).max() < 1e-4
    assert np.abs(cv - tv).max() < 1e-5


def test_cpp_net_float16_close(torch_net):
    import numpy as np
    import torch

    from dobutsu.rl.export import to_bytes

    game, net = torch_net
    obs = _obs(game, random_positions(game, 64, seed=1))
    with torch.no_grad():
        tl, tv = (t.numpy() for t in net(torch.from_numpy(obs)))
    data = to_bytes(net, "float16")
    assert len(data) < len(to_bytes(net, "float32"))
    cl, cv = _core.AZNet(data).forward(obs)
    assert np.abs(cl - tl).max() < 0.05
    assert np.abs(cv - tv).max() < 0.01


def test_one_simulation_picks_policy_argmax_random_net(torch_net):
    """読む回数が1なら、合法手のうちネットの方策がいちばん高い手を選ぶ（学習前のネットで、両ゲーム）。"""
    from dobutsu.rl.export import to_bytes

    game, net = torch_net
    cn = _core.AZNet(to_bytes(net, "float32"))
    for g in random_positions(game, 20, seed=3):
        r = CORE[game].az_search(cn, g.position, list(g.keys), 1, 0)
        assert r["move"] == _policy_argmax(game, cn, g)


def test_bad_weight_file_is_rejected():
    with pytest.raises(Exception):
        _core.AZNet(b"nope")
    with pytest.raises(Exception):
        _core.AZNet(b"DAZ1" + b"\x00" * 10)


def test_net_for_another_game_is_rejected(torch_net):
    """動物将棋のネットで京都将棋を読む（またはその逆）と、エラーになる。"""
    from dobutsu.rl.export import to_bytes

    game, net = torch_net
    other = "kyoto" if game == "dobutsu" else "dobutsu"
    cn = _core.AZNet(to_bytes(net, "float16"))
    with pytest.raises(Exception):
        CORE[other].az_search(cn, GAME_CLS[other]().position, [], 4, 0)


# ---------- リポジトリの学習済みの重み ----------


def _needs_model(game):
    return pytest.mark.skipif(not model_path(game).is_file(), reason=f"models/alphazero_{game}.bin がない")


@pytest.mark.parametrize("game", [pytest.param(g, marks=_needs_model(g)) for g in GAMES])
def test_shipped_model_loads(game):
    net = _core.AZNet(model_path(game).read_bytes())
    assert net.game == game
    assert net.num_actions == (180 if game == "dobutsu" else ky.NUM_ACTIONS)


@pytest.mark.parametrize("game", [pytest.param(g, marks=_needs_model(g)) for g in GAMES])
def test_one_simulation_picks_policy_argmax(game):
    """読む回数が1なら、合法手のうちネットの方策がいちばん高い手を選ぶ。"""
    np = pytest.importorskip("numpy")

    net = _core.AZNet(model_path(game).read_bytes())
    for g in random_positions(game, 30, seed=2):
        r = CORE[game].az_search(net, g.position, list(g.keys), 1, 0)
        assert r["move"] == _policy_argmax(game, net, g)
        assert r["visits"] == 1
        assert np.isfinite(r["q"])


@pytest.mark.parametrize("game", [pytest.param(g, marks=_needs_model(g)) for g in GAMES])
def test_alphazero_agent_plays_a_game(game):
    specs, make = (AGENT_SPECS, create_agent) if game == "dobutsu" else (ky_agents.AGENT_SPECS, ky_agents.create_agent)
    assert any(s.kind == "alphazero" for s in specs)
    a = make("alphazero", simulations=16)
    b = make("greedy")
    g = GAME_CLS[game]()
    while not g.is_over and g.ply < 60:
        ai = a if g.ply % 2 == 0 else b
        m = ai.select_move(g)
        assert m in g.position.legal_moves()
        g.play(m)
    assert a.last_info.nodes == 16


def test_alphago_agent_uses_its_own_weights():
    """AlphaGo型（完全解析をまねてから強化学習したネット）は、AlphaZero型と同じしくみで別の重みを読む。"""
    from dobutsu.agents.alphazero import ALPHAGO_MODEL_PATH, alphago_available

    if not alphago_available():
        pytest.skip("models/alphago_dobutsu.bin がない")
    assert any(s.kind == "alphago" for s in AGENT_SPECS)
    a = create_agent("alphago", simulations=16)
    assert a.model == ALPHAGO_MODEL_PATH and a.net.game == "dobutsu"
    assert a.name == "alphago(sims=16)"
    g = GAME_CLS["dobutsu"]()
    while not g.is_over and g.ply < 40:
        m = a.select_move(g)
        assert m in g.position.legal_moves()
        g.play(m)
    assert a.last_info.nodes == 16
