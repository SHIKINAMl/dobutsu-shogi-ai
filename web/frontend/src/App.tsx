import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, backendInfo, subscribe } from "@backend";
import type { AgentSpec, Analysis, GameState, HandLetter, PlayerSpec, Review, ServerStatus, Side } from "./types";
import { SIDE_NAME, parseSfen, resultText, scoreText } from "./shogi";
import { Board, type Highlight, type Selection } from "./components/Board";
import { PlayerSetup } from "./components/PlayerSetup";
import { AnalysisPanel } from "./components/AnalysisPanel";
import { MoveList } from "./components/MoveList";
import { ReviewChart } from "./components/ReviewChart";

const DEFAULT_SETUP: Record<Side, PlayerSpec> = {
  sente: { type: "human" },
  gote: { type: "ai", kind: "alphabeta", params: { depth: 6, time_limit: 0 } },
};

export default function App() {
  const [agents, setAgents] = useState<AgentSpec[]>([]);
  const [status, setStatus] = useState<ServerStatus | null>(null);
  const [setup, setSetup] = useState(DEFAULT_SETUP);
  const [aiDelay, setAiDelay] = useState(0.6);
  const [game, setGame] = useState<GameState | null>(null);
  const [viewPly, setViewPly] = useState(0);
  const [selection, setSelection] = useState<Selection>(null);
  const [flipped, setFlipped] = useState(false);
  const [showDirections, setShowDirections] = useState(true);
  const [showAnalysis, setShowAnalysis] = useState(true);
  const [depth, setDepth] = useState(6);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [review, setReview] = useState<Review | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [hint, setHint] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const followLatest = useRef(true);

  // ---------- サーバーの情報 ----------
  const refreshAgents = useCallback(() => {
    api.agents().then(setAgents).catch((e) => setError(String(e)));
    api.status().then(setStatus).catch(() => {});
  }, []);
  useEffect(refreshAgents, [refreshAgents]);
  useEffect(() => {
    if (status?.perfect !== "loading") return;
    const t = window.setInterval(() => api.status().then(setStatus), 1500);
    return () => window.clearInterval(t);
  }, [status?.perfect]);

  // ---------- 対局の状態を受け取る ----------
  const applyState = useCallback((s: GameState) => {
    setGame((old) => (old && old.id === s.id && old.version > s.version ? old : s));
  }, []);
  useEffect(() => {
    if (!game?.id) return;
    return subscribe(game.id, applyState);
  }, [game?.id, applyState]);
  useEffect(() => {
    if (!game) return;
    if (followLatest.current || viewPly > game.ply) setViewPly(game.ply);
    setSelection(null);
    setHint(false);
  }, [game?.ply, game?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (f: () => Promise<GameState | void>) => {
    try {
      setError(null);
      const s = await f();
      if (s) applyState(s);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const newGame = () => run(async () => {
    followLatest.current = true;
    const s = await api.newGame(setup.sente, setup.gote, aiDelay);
    setViewPly(0);
    setAnalysis(null);
    setReview(null);
    if (setup.sente.type === "ai" && setup.gote.type === "human") setFlipped(true);
    if (setup.sente.type === "human" && setup.gote.type === "ai") setFlipped(false);
    return s;
  });

  // ---------- 表示する局面 ----------
  const atLatest = !!game && viewPly === game.ply;
  const position = useMemo(() => {
    if (!game) return null;
    return atLatest ? game.position : parseSfen(game.positions[viewPly]);
  }, [game, viewPly, atLatest]);

  const humanToMove = !!game && game.result === "ongoing" && game.players[game.position.side_to_move].type === "human";
  const interactive = atLatest && humanToMove && !game!.thinking;

  // ---------- 解析・振り返り ----------
  useEffect(() => {
    if (!game || !showAnalysis) return;
    let cancelled = false;
    setAnalysisLoading(true);
    const t = window.setTimeout(() => {
      api.analysis(game.id, viewPly, depth)
        .then((a) => !cancelled && setAnalysis(a))
        .catch(() => {})
        .finally(() => !cancelled && setAnalysisLoading(false));
    }, 150);
    return () => { cancelled = true; window.clearTimeout(t); };
  }, [game?.id, game?.ply, viewPly, depth, showAnalysis]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!game) return;
    api.review(game.id).then(setReview).catch(() => {});
  }, [game?.id, game?.ply]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---------- 盤のクリック ----------
  const legal = game && atLatest ? game.legal_moves : [];
  const targets = useMemo(() => {
    if (!selection) return [];
    const prefix = selection.kind === "board" ? selection.square : `${selection.piece}*`;
    return legal.filter((m) => m.startsWith(prefix)).map((m) => m.slice(2, 4));
  }, [selection, legal]);

  const play = (move: string) => run(() => {
    followLatest.current = true;
    setSelection(null);
    return api.move(game!.id, move);
  });

  const onSquareClick = (sq: string) => {
    if (!position) return;
    if (selection && targets.includes(sq)) {
      const from = selection.kind === "board" ? selection.square : `${selection.piece}*`;
      return play(from + sq);
    }
    const [r, c] = [Number(sq[1]) - 1, "ABC".indexOf(sq[0])];
    const cell = position.board[r][c];
    if (cell && cell.owner === position.side_to_move && legal.some((m) => m.startsWith(sq))) {
      setSelection(selection?.kind === "board" && selection.square === sq ? null : { kind: "board", square: sq });
    } else {
      setSelection(null);
    }
  };
  const onHandClick = (side: Side, piece: HandLetter) => {
    if (!position || side !== position.side_to_move) return;
    setSelection(selection?.kind === "hand" && selection.piece === piece ? null : { kind: "hand", piece });
  };

  const selectPly = (p: number) => {
    if (!game) return;
    followLatest.current = p === game.ply;
    setViewPly(p);
    setSelection(null);
  };

  // ---------- 盤に描く矢印 ----------
  const bestMove = analysis && analysis.ply === viewPly ? analysis.moves.find((m) => m.best)?.move : undefined;
  let highlight: Highlight | null = null;
  if (hover) highlight = { move: hover, color: "#2563eb" };
  else if (hint && bestMove) highlight = { move: bestMove, color: "#16a34a" };

  const lastMove = game && viewPly > 0 ? game.moves[viewPly - 1] : null;
  const bothAi = game && game.players.sente.type === "ai" && game.players.gote.type === "ai";
  const lastInfo = game && viewPly > 0 ? game.ai_info[viewPly - 1] : null;

  return (
    <div className="app">
      <header>
        <h1>🦁 動物将棋 AI Lab</h1>
        <span className="muted small">
          {backendInfo.mode === "browser"
            ? (backendInfo.perfectOnline
              ? "ブラウザ版：C++のエンジンを WebAssembly で動かしています。完全解析の表（2.5億局面を137MBに圧縮）から、必要な部分だけを読み込みます"
              : "ブラウザ版：C++のエンジンを WebAssembly で動かしています（完全解析のAIはローカル版のみ）")
            : `完全解析: ${{ ready: "読み込み済み", loading: "読み込み中…", missing: "表がありません（uv run dobutsu-solve）", error: "読み込み失敗" }[status?.perfect ?? "missing"]}`}
        </span>
      </header>

      <main>
        <section className="left">
          <div className="panel">
            <h3>対局の設定</h3>
            <PlayerSetup side="sente" value={setup.sente} agents={agents} onChange={(v) => setSetup({ ...setup, sente: v })} />
            <PlayerSetup side="gote" value={setup.gote} agents={agents} onChange={(v) => setSetup({ ...setup, gote: v })} />
            {setup.sente.type === "ai" && setup.gote.type === "ai" && (
              <label className="row param">
                <span className="param-label">AI同士の1手の間隔</span>
                <input type="range" min={0} max={3} step={0.1} value={aiDelay} onChange={(e) => setAiDelay(Number(e.target.value))} />
                <span className="param-value">{aiDelay.toFixed(1)}秒</span>
              </label>
            )}
            <div className="row">
              <button className="primary" onClick={newGame}>新しい対局</button>
              {game && (
                <button onClick={() => run(() => api.setPlayers(game.id, setup))} title="今の局面から、上の設定で続ける">
                  この設定で続ける
                </button>
              )}
            </div>
          </div>
          {game && <MoveList game={game} viewPly={viewPly} onSelect={selectPly} />}
        </section>

        <section className="center">
          {game && position ? (
            <>
              <div className="status-line">
                {game.result !== "ongoing" ? (
                  <span className="result">{resultText(game.result, game.end_reason)}</span>
                ) : (
                  <span>
                    <b>{SIDE_NAME[game.position.side_to_move]}</b>（{game.players[game.position.side_to_move].name}）の手番
                    {game.thinking && <span className="thinking"> 考え中…</span>}
                    {game.paused && <span className="muted"> 一時停止中</span>}
                  </span>
                )}
                {!atLatest && <span className="badge gray">{viewPly}手目を表示中</span>}
                {game.repetition_warning && atLatest && <span className="badge red">千日手に注意：次に同じ局面を作ると負け</span>}
              </div>
              <Board position={position} flipped={flipped} selection={selection} targets={targets}
                lastMove={lastMove} highlight={highlight} showDirections={showDirections}
                interactive={interactive} onSquareClick={onSquareClick} onHandClick={onHandClick} />
              <div className="row controls">
                <button onClick={() => run(() => api.undo(game.id))} disabled={game.ply === 0}>待った</button>
                {bothAi && game.result === "ongoing" && (
                  <button onClick={() => run(() => api.pause(game.id, !game.paused))}>{game.paused ? "再開" : "一時停止"}</button>
                )}
                <button onClick={() => setHint(!hint)} disabled={!showAnalysis}>{hint ? "ヒントを消す" : "ヒント"}</button>
                <button onClick={() => setFlipped(!flipped)}>盤を反転</button>
                <label className="row small"><input type="checkbox" checked={showDirections} onChange={(e) => setShowDirections(e.target.checked)} />動ける方向</label>
                <label className="row small"><input type="checkbox" checked={showAnalysis} onChange={(e) => setShowAnalysis(e.target.checked)} />解析</label>
              </div>
              {lastInfo && (
                <p className="muted small">
                  {viewPly}手目（AI）: 評価値 {scoreText(lastInfo.score)}
                  {lastInfo.depth ? ` / 深さ ${lastInfo.depth}` : ""}
                  {lastInfo.nodes ? ` / ${lastInfo.nodes.toLocaleString()} 局面` : ""}
                  {lastInfo.seconds != null ? ` / ${lastInfo.seconds.toFixed(2)} 秒` : ""}
                  {lastInfo.pv.length > 1 ? ` / 読み筋 ${lastInfo.pv.join(" ")}` : ""}
                </p>
              )}
              {selection && targets.length > 0 && <p className="muted small">緑の点のマスをクリックすると、そこに{selection.kind === "hand" ? "打ち" : "動かし"}ます。</p>}
              {game.error && <p className="error">{game.error}</p>}
            </>
          ) : (
            <div className="welcome">
              <h2>動物将棋のAIと対局・解析できます</h2>
              <p>左で先手・後手を「人」か「AI」に決めて、「新しい対局」を押してください。</p>
              <ul>
                <li>ライオンを取るか、ライオンが相手の陣地（いちばん奥の段）に入って次の手番まで取られなければ勝ち。</li>
                <li>取った駒は自分の持ち駒になり、空いたマスに打てます。</li>
                <li>ひよこは相手の陣地に入ると、にわとりになります。</li>
                <li>同じ局面を3回目に作った側が負け（千日手）。</li>
              </ul>
            </div>
          )}
          {error && <p className="error">{error}</p>}
          {game && <ReviewChart review={review} viewPly={viewPly} onSelect={selectPly} />}
        </section>

        <section className="right">
          {game && position && showAnalysis && (
            <AnalysisPanel analysis={analysis} loading={analysisLoading} position={position} depth={depth}
              onDepth={(d) => setDepth(Math.max(1, Math.min(12, d || 1)))} onHover={setHover} />
          )}
        </section>
      </main>
      <footer className="muted small">
        マス: 左から A・B・C、上から 1〜4（先手は下側）。指し手は「B3B2」（移動）や「C*B2」（ひよこを打つ）と書きます。
      </footer>
    </div>
  );
}
