"""Web版GUIのサーバー（FastAPI）。

    uv run dobutsu-gui            # http://localhost:8000 を開く

画面（React）は web/frontend にあり、ビルドすると python/dobutsu/web/static に出力される。
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import threading
import time
import uuid
import webbrowser
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import Color
from .session import GameSession, PerfectLoader, PlayerConfig, analyze, clone_game, review
from .variants import get_variant, kyoto_analyze

STATIC_DIR = Path(__file__).parent / "static"
MAX_SESSIONS = 50


class PlayerSpec(BaseModel):
    type: Literal["human", "ai"] = "human"
    kind: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)

    def config(self) -> PlayerConfig:
        return PlayerConfig(self.type, self.kind, dict(self.params))


class NewGameRequest(BaseModel):
    variant: Literal["dobutsu", "kyoto"] = "dobutsu"
    sente: PlayerSpec = PlayerSpec()
    gote: PlayerSpec = PlayerSpec(type="ai", kind="alphabeta", params={"depth": 6})
    start: str | None = None
    ai_delay: float = Field(0.6, ge=0.0, le=5.0, description="AI同士のとき、1手ごとに待つ秒数")


class MoveRequest(BaseModel):
    move: str


class UndoRequest(BaseModel):
    plies: int | None = Field(None, ge=1)


class PlayersRequest(BaseModel):
    sente: PlayerSpec | None = None
    gote: PlayerSpec | None = None


class PauseRequest(BaseModel):
    paused: bool


def create_app(static_dir: Path | None = STATIC_DIR, perfect_path: Path | None = None) -> FastAPI:
    perfect = PerfectLoader(perfect_path)
    sessions: dict[str, GameSession] = {}

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        perfect.start()
        yield

    app = FastAPI(title="Shogi AI Lab", lifespan=lifespan)
    app.state.sessions = sessions
    app.state.perfect = perfect

    # ---------- 共通 ----------

    def get_session(sid: str) -> GameSession:
        s = sessions.get(sid)
        if s is None:
            raise HTTPException(404, "対局が見つかりません")
        return s

    async def broadcast(s: GameSession) -> None:
        state = s.state()
        for ws in list(s.subscribers):
            try:
                await ws.send_json({"type": "state", "state": state})
            except Exception:  # noqa: BLE001
                s.subscribers.discard(ws)

    async def run_ai(s: GameSession) -> None:
        """AIの手番が続くかぎり、AIに指させる。"""
        try:
            while s.ai_to_move() and not s.paused:
                version = s.version
                color = s.game.position.side_to_move
                agent = s.agents[color]
                snapshot = clone_game(s.game)
                s.thinking = True
                await broadcast(s)
                t0 = time.perf_counter()
                try:
                    move = await asyncio.to_thread(agent.select_move, snapshot)
                except Exception as e:  # noqa: BLE001
                    s.error = f"{agent.name}: {e}"
                    break
                if s.both_ai():  # 観戦しやすいように、AI同士のときは少し待つ
                    rest = s.ai_delay - (time.perf_counter() - t0)
                    if rest > 0:
                        await asyncio.sleep(rest)
                if s.version != version:  # 思考中に待った・対局者の変更があった
                    continue
                s.play_ai(move, agent.last_info)
                s.thinking = False
                await broadcast(s)
        finally:
            s.thinking = False
            await broadcast(s)

    def schedule_ai(s: GameSession) -> None:
        if s.ai_to_move() and not s.paused and (s.task is None or s.task.done()):
            s.task = asyncio.create_task(run_ai(s))

    def check_players(variant: str, *specs: PlayerSpec | None) -> None:
        if variant != "dobutsu":
            return
        for spec in specs:
            if spec and spec.type == "ai" and spec.kind in ("perfect", "teacher") and not perfect.available:
                raise HTTPException(400, "完全解析の表がありません（uv run dobutsu-solve で作れます）")

    # ---------- API ----------

    @app.get("/api/status")
    def status() -> dict[str, Any]:
        return {"perfect": perfect.status, "perfect_error": perfect.error, "sessions": len(sessions)}

    @app.get("/api/agents")
    def agents(variant: str = "dobutsu") -> list[dict[str, Any]]:
        try:
            v = get_variant(variant)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        out = []
        for spec in v.agent_specs:
            d = spec.to_dict()
            d["available"] = not spec.needs_perfect_table or perfect.available
            out.append(d)
        return out

    @app.post("/api/games")
    async def new_game(req: NewGameRequest) -> dict[str, Any]:
        check_players(req.variant, req.sente, req.gote)
        try:
            v = get_variant(req.variant)
            s = GameSession(uuid.uuid4().hex[:12], v.new_game(req.start),
                            {Color.SENTE: req.sente.config(), Color.GOTE: req.gote.config()}, req.ai_delay, v)
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e)) from e
        if len(sessions) >= MAX_SESSIONS:  # 古い対局から消す
            del sessions[next(iter(sessions))]
        sessions[s.id] = s
        schedule_ai(s)
        return s.state()

    @app.get("/api/games/{sid}")
    def get_game(sid: str) -> dict[str, Any]:
        return get_session(sid).state()

    @app.post("/api/games/{sid}/moves")
    async def play(sid: str, req: MoveRequest) -> dict[str, Any]:
        s = get_session(sid)
        try:
            s.play_human(req.move)
        except PermissionError as e:
            raise HTTPException(409, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        await broadcast(s)
        schedule_ai(s)
        return s.state()

    @app.post("/api/games/{sid}/undo")
    async def undo(sid: str, req: UndoRequest) -> dict[str, Any]:
        s = get_session(sid)
        s.undo(req.plies)
        s.error = None
        await broadcast(s)
        schedule_ai(s)
        return s.state()

    @app.post("/api/games/{sid}/players")
    async def set_players(sid: str, req: PlayersRequest) -> dict[str, Any]:
        s = get_session(sid)
        check_players(s.variant.id, req.sente, req.gote)
        players = {}
        if req.sente:
            players[Color.SENTE] = req.sente.config()
        if req.gote:
            players[Color.GOTE] = req.gote.config()
        try:
            s.set_players(players)
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e)) from e
        s.error = None
        await broadcast(s)
        schedule_ai(s)
        return s.state()

    @app.post("/api/games/{sid}/pause")
    async def pause(sid: str, req: PauseRequest) -> dict[str, Any]:
        s = get_session(sid)
        s.paused = req.paused
        s.version += 1
        await broadcast(s)
        schedule_ai(s)
        return s.state()

    @app.get("/api/games/{sid}/analysis")
    async def analysis(sid: str, ply: int | None = None, depth: int = 6) -> dict[str, Any]:
        s = get_session(sid)
        p = s.game.ply if ply is None else max(0, min(ply, s.game.ply))
        g = clone_game(s.game, p)
        if s.variant.id == "kyoto":
            return await asyncio.to_thread(kyoto_analyze, g, max(1, min(depth, 6)))
        return await asyncio.to_thread(analyze, g, perfect.table, max(1, min(depth, 12)))

    @app.get("/api/games/{sid}/review")
    async def game_review(sid: str) -> dict[str, Any]:
        s = get_session(sid)
        if not s.variant.uses_perfect_table:
            return {"available": False, "points": [], "mistakes": []}
        return await asyncio.to_thread(review, clone_game(s.game), perfect.table)

    @app.websocket("/ws/games/{sid}")
    async def ws_game(ws: WebSocket, sid: str) -> None:
        s = sessions.get(sid)
        await ws.accept()
        if s is None:
            await ws.close(code=4404)
            return
        s.subscribers.add(ws)
        try:
            await ws.send_json({"type": "state", "state": s.state()})
            while True:
                await ws.receive_text()  # 画面からのメッセージは使わない（接続の維持のみ）
        except WebSocketDisconnect:
            pass
        finally:
            s.subscribers.discard(ws)

    # ---------- 画面 ----------
    if static_dir and (static_dir / "index.html").exists():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
    else:
        @app.get("/")
        def no_frontend() -> dict[str, str]:
            return {"message": "画面がビルドされていません。web/frontend で npm run build を実行してください。"}

    return app


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser(description="動物将棋AI のWeb版GUIを起動する")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true", help="ブラウザを自動で開かない")
    args = ap.parse_args()
    url = f"http://localhost:{args.port}"
    print(f"Dobutsu Shogi AI Lab: {url}")
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
