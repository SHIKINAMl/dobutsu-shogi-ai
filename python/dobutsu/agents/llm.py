"""LLM（大規模言語モデル）に指し手を選ばせる AI。

局面（SFEN という文字列）・駒の読み方・指せる手の一覧を文章で渡し、その中から1手と短い理由を
JSON で答えさせる。答えの形は JSON Schema で縛り、手は「指せる手の一覧」の中からしか選べないようにする。

使う LLM は環境変数 DOBUTSU_LLM で選ぶ（料金がかからない Ollama が既定）。
    ollama     手元で動かす無料の LLM（https://ollama.com）。モデルは OLLAMA_MODEL（既定 qwen2.5:7b）
    anthropic  Claude の API。キーは ANTHROPIC_API_KEY（`ant auth login` でも可）。料金は 1手ごとにかかる
料金の上がりすぎを防ぐため、1局で LLM を呼ぶ回数に上限（max_calls）を設ける。上限を超えたら指せない（エラー）。
"""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Any

from .base import Agent, MoveInfo

# 駒の文字の読み方（大文字が先手＝下側、小文字が後手＝上側）
LEGEND = {
    "dobutsu": "L ライオン（全方向に1マス）、E ぞう（斜めに1マス）、G きりん（縦横に1マス）、"
               "C ひよこ（前に1マス）、H にわとり（ひよこが成った駒。斜め後ろ以外に1マス）",
    "kyoto": "K 玉、P 歩、R 飛、T と、L 香、S 銀、B 角、G 金、N 桂。"
             "京都将棋では、玉以外の駒は動かすたびに裏返る（歩⇔飛、と⇔香、銀⇔角、金⇔桂）",
}
RULES = {
    "dobutsu": "どうぶつしょうぎ（3×4マス）。相手のライオンを取るか、自分のライオンが相手の陣地（いちばん奥の段）に入って"
               "次の手番まで取られなければ勝ち。取った駒は持ち駒になり、空いたマスに打てる。",
    "kyoto": "京都将棋（5×5マス）。相手の玉を詰ませると勝ち。取った駒は持ち駒になり、好きな面で打てる。",
}
MODELS = {"cheap": "claude-haiku-5-5", "smart": "claude-sonnet-5-5"}


def build_prompt(game_name: str, sfen: str, legal: list[str]) -> tuple[str, str]:
    system = ("あなたは将棋の一種のゲームを指すプレイヤーです。与えられた局面で、指せる手の一覧から最も良いと思う1手を選び、"
              "理由を日本語40字以内で答えてください。")
    user = (f"ゲーム：{RULES[game_name]}\n"
            f"駒：{LEGEND[game_name]}\n"
            "局面（SFEN）：盤は上の段から順に「/」で区切る。数字は空きマスの数。大文字が先手（下側）、小文字が後手（上側）。"
            "その後ろは手番（b 先手・w 後手）と持ち駒。\n"
            f"{sfen}\n"
            "マスは列 A,B,C,…（左から）と段 1,2,…（上から）で表す。手は「B3B2」（B3 の駒を B2 へ）、"
            "「C*B2」（持ち駒 C を B2 に打つ）の形。\n"
            f"指せる手：{', '.join(legal)}")
    return system, user


def answer_schema(legal: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {"move": {"type": "string", "enum": legal}, "reason": {"type": "string"}},
        "required": ["move", "reason"],
        "additionalProperties": False,
    }


class LLMAgent(Agent):
    kind = "llm"

    def __init__(self, smart: bool = False, max_calls: int = 60, game: str = "dobutsu",
                 provider: str | None = None) -> None:
        super().__init__()
        self.game_name = game
        self.provider = provider or os.environ.get("DOBUTSU_LLM", "ollama")
        self.model = MODELS["smart" if smart else "cheap"] if self.provider == "anthropic" else \
            os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")
        self.max_calls = max(1, int(max_calls))
        self.calls = 0

    @property
    def name(self) -> str:
        return f"llm({self.provider}:{self.model})"

    def reset(self) -> None:
        self.calls = 0

    def select_move(self, game: Any) -> Any:
        if self.calls >= self.max_calls:
            raise RuntimeError(f"LLM を呼ぶ回数が1局の上限（{self.max_calls}回）に達しました")
        legal = {str(m): m for m in game.position.legal_moves()}
        system, user = build_prompt(self.game_name, str(game.position), list(legal))
        self.calls += 1
        ask = self._ask_anthropic if self.provider == "anthropic" else self._ask_ollama
        answer = ask(system, user, answer_schema(list(legal)))
        move = answer.get("move")
        if move not in legal:
            raise RuntimeError(f"LLM が指せない手を答えました: {move}")
        self.last_info = MoveInfo(pv=[move], comment=str(answer.get("reason", ""))[:80])
        return legal[move]

    def _ask_anthropic(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        import anthropic  # 使うときだけ読み込む（uv sync --group llm）

        client = anthropic.Anthropic()
        r = client.messages.create(
            model=self.model, max_tokens=2048, system=system,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": user}],
        )
        if r.stop_reason == "refusal":
            raise RuntimeError("LLM が答えませんでした")
        text = next(b.text for b in r.content if b.type == "text")
        return json.loads(text)

    def _ask_ollama(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        url = os.environ.get("OLLAMA_URL", "http://localhost:11434") + "/api/chat"
        body = {"model": self.model, "stream": False, "format": schema,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as res:
            return json.loads(json.loads(res.read())["message"]["content"])
