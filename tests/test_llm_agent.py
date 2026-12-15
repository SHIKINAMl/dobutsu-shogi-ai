"""LLM の AI（python/dobutsu/agents/llm.py）のテスト。LLM は呼ばず、答えを差し替えて確かめる。"""

import pytest

from dobutsu import Game
from dobutsu import kyoto as ky
from dobutsu.agents import create_agent
from dobutsu.agents.llm import LLMAgent, answer_schema, build_prompt
from dobutsu.kyoto.agents import create_agent as kyoto_agent


@pytest.mark.parametrize("game", ["dobutsu", "kyoto"])
def test_prompt_lists_every_legal_move_and_schema_allows_only_them(game):
    g = Game() if game == "dobutsu" else ky.Game()
    legal = [str(m) for m in g.position.legal_moves()]
    _, user = build_prompt(game, str(g.position), legal)
    assert all(m in user for m in legal) and str(g.position) in user
    assert answer_schema(legal)["properties"]["move"]["enum"] == legal


def test_agent_plays_the_answered_move_and_keeps_the_reason(monkeypatch):
    a = create_agent("llm", max_calls=2)
    g = Game()
    first = str(g.position.legal_moves()[0])
    monkeypatch.setattr(LLMAgent, "_ask_ollama", lambda self, s, u, sc: {"move": first, "reason": "様子を見る"})
    assert str(a.select_move(g)) == first
    assert a.last_info.comment == "様子を見る"


def test_agent_rejects_an_illegal_answer_and_stops_at_the_call_limit(monkeypatch):
    a = kyoto_agent("llm", max_calls=1)
    g = ky.Game()
    monkeypatch.setattr(LLMAgent, "_ask_ollama", lambda self, s, u, sc: {"move": "Z9Z9", "reason": ""})
    with pytest.raises(RuntimeError, match="指せない手"):
        a.select_move(g)
    with pytest.raises(RuntimeError, match="上限"):
        a.select_move(g)
    a.reset()
    assert a.calls == 0
