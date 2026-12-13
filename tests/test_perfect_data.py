"""完全解析の表から作る学習データ（rl/perfect_data.py）のテスト。小さな表（ひよことライオンだけ）で確かめる。"""

import random

import pytest

np = pytest.importorskip("numpy")

from dobutsu import Game, Position, _core  # noqa: E402
from dobutsu.perfect import best_moves  # noqa: E402

SMALL_START = "1l1/1c1/1C1/1L1 b -"


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    d = tmp_path_factory.mktemp("perfect_data")
    table, _ = _core.solve(Position.from_string(SMALL_START), 22, False)
    path = d / "small.bin"
    table.save(str(path))
    return table, path


def test_uniform_rows_match_table(small):
    from dobutsu.rl.encoding import encode, get_spec, move_to_action
    from dobutsu.rl.perfect_data import Collector, sample_uniform, unpack_mask

    table, path = small
    spec = get_spec("dobutsu")
    col = Collector(spec, holdout=set(), capacity=300)
    stats = sample_uniform(table, spec, col, 300, 1.0, random.Random(0), path, log_every=1e9)
    assert len(col) == 300 and stats["win1_dropped"] == 0
    arr = col.arrays()
    legal = unpack_mask(arr["legal"], spec.num_actions)
    best = unpack_mask(arr["best"], spec.num_actions)
    keep = unpack_mask(arr["keep"], spec.num_actions)
    for i in range(len(arr["key"])):
        p = Position.from_key(int(arr["key"][i]))
        assert np.array_equal(arr["obs"][i] * arr["obs_scale"][:, None, None], encode(spec, p))
        assert set(np.flatnonzero(legal[i])) == {move_to_action(spec, p, m) for m in p.legal_moves()}
        assert set(np.flatnonzero(best[i])) == {move_to_action(spec, p, m) for m in best_moves(table, Game(p))}
        assert (best[i] <= keep[i]).all() and (keep[i] <= legal[i]).all()
        v = table.probe(p)
        expected = {"WIN": 1, "LOSS": -1}.get(v.outcome.name, 0)
        assert arr["outcome"][i] == expected
        assert arr["distance"][i] == (v.distance if expected else 0)


def test_win1_positions_are_thinned_and_duplicates_counted(small):
    from dobutsu.rl.encoding import get_spec
    from dobutsu.rl.perfect_data import WIN_IN_1, Collector, label, sample_uniform

    table, path = small
    spec = get_spec("dobutsu")
    col = Collector(spec, holdout=set(), capacity=200)
    sample_uniform(table, spec, col, 200, 0.0, random.Random(1), path, log_every=1e9)
    arr = col.arrays()
    assert not ((arr["outcome"] == 1) & (arr["distance"] == 1)).any()

    p = Position.from_key(int(arr["key"][0]))
    lab = label(table, spec, p)
    assert lab["top"] != WIN_IN_1
    assert col.add(p.mirrored(), lab, 1) is False  # 左右反転は同じ局面として数える
    assert col.arrays()["visits"][0] == 2


def test_holdout_flag(small):
    from dobutsu.rl.encoding import get_spec
    from dobutsu.rl.perfect_data import Collector, label

    table, _ = small
    spec = get_spec("dobutsu")
    p = Position.from_string(SMALL_START)
    col = Collector(spec, holdout={p.canonical_key()}, capacity=2)
    col.add(p, label(table, spec, p), 1)
    q = p.after(p.legal_moves()[0])
    col.add(q, label(table, spec, q), 1)
    assert col.arrays()["heldout"].tolist() == [True, False]
