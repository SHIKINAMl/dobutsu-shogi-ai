"""AlphaZero型の部品（左右反転・MCTS・自己対戦・学習）のテスト。PyTorch がなければ飛ばす。

MCTS は C++ 版（rl/mcts.py → core/include/rl/mcts.hpp）と Python の参照実装（rl/mcts_ref.py）を
同じ評価関数で動かし、入力の作り方と訪問回数が一致することを確かめる。
"""

import random

import pytest

np = pytest.importorskip("numpy")
torch = pytest.importorskip("torch")

from dobutsu import Game, Position, _core  # noqa: E402
from dobutsu.rl.alphazero import ReplayBuffer, TrainConfig, self_play, train_steps  # noqa: E402
from dobutsu.rl.encoding import encode, get_spec, legal_mask, mirror_action_perm  # noqa: E402
from dobutsu.rl.mcts import BatchMCTS, MCTSConfig  # noqa: E402
from dobutsu.rl.mcts_ref import MCTS as RefMCTS  # noqa: E402
from dobutsu.rl.mcts_ref import Tree as RefTree  # noqa: E402
from dobutsu.rl.mcts_ref import choose_index, visit_policy  # noqa: E402
from dobutsu.rl.net import Evaluator, NetConfig, PolicyValueNet  # noqa: E402

SPEC = get_spec("dobutsu")
GAMES = ["dobutsu", "kyoto"]


def uniform_eval(obs):
    return np.zeros((len(obs), SPEC.num_actions), np.float32), np.zeros(len(obs), np.float32)


def linear_eval(spec, seed=0):
    """入力の1次式で方策と価値を出す決まった評価関数。1局面ずつ計算するので、まとめ方で結果が変わらない。"""
    rng = np.random.default_rng(seed)
    size = int(np.prod(spec.obs_shape))
    w = rng.normal(size=(size, spec.num_actions)) * 0.5
    wv = rng.normal(size=size) * 0.3

    def ev(obs):
        x = obs.reshape(len(obs), -1).astype(np.float64)
        logits = np.array([xi @ w for xi in x], dtype=np.float32)
        values = np.array([np.tanh(xi @ wv) for xi in x], dtype=np.float32)
        return logits, values

    return ev


def random_positions(spec=SPEC, n=40, seed=0, max_plies=20):
    rng = random.Random(seed)
    out = []
    while len(out) < n:
        p = spec.position_cls.initial()
        for _ in range(rng.randrange(0, max_plies)):
            if p.is_terminal:
                break
            p = p.after(rng.choice(p.legal_moves()))
        if not p.is_terminal:
            out.append(p)
    return out


def test_mirror():
    perm = mirror_action_perm(SPEC)
    assert sorted(perm.tolist()) == list(range(SPEC.num_actions))
    assert np.array_equal(perm[perm], np.arange(SPEC.num_actions))  # 2回で元に戻る
    for p in random_positions():
        m = p.mirrored()
        assert np.array_equal(encode(SPEC, m), encode(SPEC, p)[..., ::-1])
        assert np.array_equal(legal_mask(SPEC, m)[perm], legal_mask(SPEC, p))


@pytest.mark.parametrize("game", GAMES)
def test_cpp_encode_matches_python(game):
    spec = get_spec(game)
    core = _core if game == "dobutsu" else _core.kyoto
    for p in random_positions(spec, 60, seed=5, max_plies=40):
        assert np.array_equal(core.encode_planes(p), encode(spec, p))


@pytest.mark.parametrize("game", GAMES)
def test_cpp_mcts_matches_reference(game):
    """同じ評価関数なら、C++ 版と参照実装で root の訪問回数・方策の目標が一致する。"""
    spec = get_spec(game)
    ev = linear_eval(spec, seed=1)
    n, sims = (12, 96) if game == "dobutsu" else (4, 48)
    positions = random_positions(spec, n, seed=7, max_plies=30)
    ref = RefMCTS(spec, ev, MCTSConfig())
    trees = [RefTree(p) for p in positions]
    ref.search(trees, sims)
    cpp = BatchMCTS(spec, ev, len(positions))
    for i, p in enumerate(positions):
        cpp.set_root(i, p)
    cpp.search(list(range(len(positions))), sims)
    pis = cpp.policies(list(range(len(positions))))
    for i, t in enumerate(trees):
        assert [str(m) for m in cpp.root_moves(i)] == [str(m) for m in t.root.moves]
        assert cpp.root_visits(i) == t.root.N.tolist()
        assert np.allclose(cpp.root_priors(i), t.root.prior)
        assert np.allclose(pis[i], visit_policy(spec, t.root))
        assert abs(cpp.root_q(i) - t.root.q()) < 1e-9


def test_mcts_finds_immediate_win():
    found = 0
    for p in random_positions(n=200, seed=3):
        if not any(p.after(m).is_terminal for m in p.legal_moves()):
            continue
        tree = RefTree(p)
        RefMCTS(SPEC, uniform_eval).search([tree], 64)
        assert p.after(tree.root.moves[choose_index(tree.root, 0.0, np.random.default_rng(0))]).is_terminal
        cpp = BatchMCTS(SPEC, uniform_eval, 1)
        cpp.set_root(0, p)
        cpp.search([0], 64)
        assert p.after(cpp.best_move(0)).is_terminal
        assert abs(cpp.policies([0])[0].sum() - 1) < 1e-5
        found += 1
    assert found > 0


def _reverse(pos, m):
    for r in pos.legal_moves():
        if not r.is_drop and r.from_square == m.to_square and r.to_square == m.from_square:
            return r
    return None


def _repetition_game():
    """行って戻る手順を2回くり返し、次の1手で千日手（3回目）になる対局と、その手。"""
    g = Game()
    p0 = g.position
    for a in p0.legal_moves():
        if a.is_drop or p0.cell(a.to_square) is not None:
            continue
        p1 = p0.after(a)
        for b in p1.legal_moves():
            if b.is_drop or p1.cell(b.to_square) is not None:
                continue
            p2 = p1.after(b)
            ra = _reverse(p2, a)
            if ra is None or p2.cell(ra.to_square) is not None:
                continue
            p3 = p2.after(ra)
            rb = _reverse(p3, b)
            if rb is None or p3.cell(rb.to_square) is not None:
                continue
            for mv in (a, b, ra, rb, a, b, ra):
                g.play(mv)
            return g, rb
    pytest.skip("行って戻る手順が見つからない")


def test_mcts_repetition_matches_game():
    """千日手になる手は、指した側の負けとして読まれる（参照実装・C++ 版とも Game と一致）。"""
    g, rb = _repetition_game()
    assert g.would_lose_by_repetition(rb)
    tree = RefTree(g.position, g.keys)
    ref = RefMCTS(SPEC, uniform_eval, MCTSConfig())
    ref.search([tree], 16)
    i = [str(m) for m in tree.root.moves].index(str(rb))
    child = ref._child(tree, tree.root, i, [])
    assert child.terminal and child.value == 1.0

    # C++ 版：同じ評価関数で、訪問回数が参照実装と一致し、千日手の手はほとんど読まれない
    ev = linear_eval(SPEC, seed=2)
    tree = RefTree(g.position, g.keys)
    RefMCTS(SPEC, ev).search([tree], 200)
    cpp = BatchMCTS(SPEC, ev, 1)
    cpp.set_root(0, g.position, g.keys)
    cpp.search([0], 200)
    visits = cpp.root_visits(0)
    assert visits == tree.root.N.tolist()
    q_with_history = cpp.root_q(0)
    # 履歴を渡さなければ千日手にならない（その手の値が「負け」でなくなる）ので、root の平均価値が変わる
    cpp.set_root(0, g.position)
    cpp.search([0], 200)
    assert cpp.root_q(0) != q_with_history


def test_cpp_advance_reuses_subtree():
    ev = linear_eval(SPEC, seed=3)
    cpp = BatchMCTS(SPEC, ev, 1)
    p = Position.initial()
    cpp.set_root(0, p)
    cpp.search([0], 200)
    actions, visits = cpp.root_actions(0), cpp.root_visits(0)
    j = int(np.argmax(visits))
    move = cpp.root_moves(0)[j]
    cpp.advance(0, actions[j])
    assert cpp.root_position(0) == p.after(move)
    # 子の局面は、最初の訪問で展開されるので、子の中の訪問回数は1少ない
    assert sum(cpp.root_visits(0)) == visits[j] - 1
    cpp.search([0], 200)
    assert sum(cpp.root_visits(0)) == 200


def test_cpp_noise_and_threads():
    ev = linear_eval(SPEC, seed=4)
    positions = random_positions(n=200, seed=9)
    plain = BatchMCTS(SPEC, ev, len(positions))
    noisy = BatchMCTS(SPEC, ev, len(positions), seed=1)
    threaded = BatchMCTS(SPEC, ev, len(positions), threads=4)
    for m in (plain, noisy, threaded):
        for i, p in enumerate(positions):
            m.set_root(i, p)
    ids = list(range(len(positions)))
    plain.search(ids, 32)
    noisy.search(ids, 32, add_noise=True)
    threaded.search(ids, 32)
    changed = 0
    for i in ids:
        assert abs(sum(noisy.root_priors(i)) - 1) < 1e-9
        changed += noisy.root_priors(i) != plain.root_priors(i)
        assert threaded.root_visits(i) == plain.root_visits(i)  # スレッドに分けても結果は同じ
    assert changed > 0


def tiny_cfg():
    cfg = TrainConfig(games=3, parallel=2, simulations=8, max_plies=30, temp_plies=4)
    cfg.net = NetConfig(channels=16, blocks=1)
    return cfg


def test_self_play_and_train():
    cfg = tiny_cfg()
    net = PolicyValueNet(cfg.net)
    rng = np.random.default_rng(0)
    data, stats = self_play(net, cfg, rng)
    n = len(data["z"])
    assert data["obs"].shape == (n, *SPEC.obs_shape)
    assert np.allclose(data["pi"].sum(1), 1, atol=1e-5)
    assert set(np.unique(data["z"])) <= {-1.0, 0.0, 1.0}
    assert stats["sente"] + stats["gote"] + stats["draw"] == cfg.games
    assert stats["plies"] == n

    buf = ReplayBuffer(1000, SPEC.obs_shape, SPEC.num_actions)
    buf.add(data["obs"], data["pi"], data["z"])
    opt = torch.optim.AdamW(net.parameters(), lr=1e-3)
    perm = torch.from_numpy(mirror_action_perm(SPEC))
    out = train_steps(net, opt, buf, 3, 16, perm, rng, torch.device("cpu"))
    assert np.isfinite(out["loss_policy"]) and np.isfinite(out["loss_value"])
    logits, value = Evaluator(net)(data["obs"][:4])
    assert logits.shape == (4, SPEC.num_actions) and value.shape == (4,)


def test_self_play_kyoto_smoke():
    cfg = TrainConfig(game="kyoto", games=2, parallel=2, simulations=8, max_plies=12, temp_plies=4)
    cfg.net = NetConfig(game="kyoto", channels=16, blocks=1)
    data, stats = self_play(PolicyValueNet(cfg.net), cfg, np.random.default_rng(0))
    assert data["obs"].shape[1:] == get_spec("kyoto").obs_shape
    assert stats["sente"] + stats["gote"] + stats["draw"] == 2
