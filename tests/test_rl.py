"""強化学習の下準備（局面の入力・行動番号・環境・データ作成）のテスト。"""

import random

import pytest

np = pytest.importorskip("numpy")

from dobutsu import Color  # noqa: E402
from dobutsu.rl import GameEnv, get_spec  # noqa: E402
from dobutsu.rl.encoding import action_to_move, encode, legal_mask, move_to_action  # noqa: E402
from dobutsu.rl.selfplay import play_games  # noqa: E402

GAMES = ["dobutsu", "kyoto"]


def random_positions(spec, n=40, seed=0):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        g = spec.game_cls()
        for _ in range(rng.randrange(0, 20)):
            if g.is_over:
                break
            g.play(rng.choice(g.position.legal_moves()))
        if not g.is_over:
            out.append(g.position)
    return out


@pytest.mark.parametrize("game", GAMES)
def test_shapes(game):
    spec = get_spec(game)
    pos = spec.position_cls.initial()
    x = encode(spec, pos)
    assert x.shape == spec.obs_shape and x.dtype == np.float32
    assert legal_mask(spec, pos).shape == (spec.num_actions,)
    # 初期局面は先後対称なので、先手番と（1手進めた）後手番で同じ種類の入力になる
    assert x[: len(spec.piece_types)].sum() == x[len(spec.piece_types): 2 * len(spec.piece_types)].sum()


@pytest.mark.parametrize("game", GAMES)
def test_actions_round_trip(game):
    spec = get_spec(game)
    for pos in random_positions(spec):
        legal = pos.legal_moves()
        mask = legal_mask(spec, pos)
        assert mask.sum() == len(legal)
        for m in legal:
            a = move_to_action(spec, pos, m)
            assert mask[a]
            assert action_to_move(spec, pos, a) == m


@pytest.mark.parametrize("game", GAMES)
def test_orientation(game):
    """後手番の局面の入力は、盤を回して先後を入れ替えた先手番の局面の入力と同じ。"""
    spec = get_spec(game)
    for pos in random_positions(spec, seed=1):
        if pos.side_to_move == Color.GOTE:
            assert np.array_equal(encode(spec, pos), encode(spec, pos.rotated()))


@pytest.mark.parametrize("game", GAMES)
def test_env_random_game(game):
    env = GameEnv(game, max_plies=120)
    obs, mask = env.reset()
    rng = np.random.default_rng(0)
    while True:
        r = env.step(int(rng.choice(np.flatnonzero(mask))))
        if r.done:
            break
        obs, mask = r.obs, r.mask
    # 打ち切りでなければ勝敗がつき、報酬は最後に指した側から見た結果（千日手を作った側は -1）
    assert r.truncated or (r.reward in (1.0, -1.0) and r.winner is not None)
    with pytest.raises(RuntimeError):
        env.step(0)


@pytest.mark.parametrize("game", GAMES)
def test_selfplay_data(game):
    data, stats = play_games(game, "greedy", "random", n=2, random_opening=2, max_plies=60)
    n = len(data["action"])
    assert data["obs"].shape[0] == n == data["mask"].shape[0] == len(data["outcome"])
    assert all(data["mask"][i, data["action"][i]] for i in range(n))
    assert sum(stats.values()) == 2
