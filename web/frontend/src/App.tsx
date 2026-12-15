import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, backendInfo, subscribe } from "@backend";
import type { AgentSpec, Analysis, GameState, HandLetter, PlayerSpec, PlayerState, Review, ServerStatus, Side } from "./types";
import { SIDE_NAME, parseSfen, resultText, scoreText } from "./shogi";
import { Board, type Highlight, type Selection } from "./components/Board";
import { PlayerSetup } from "./components/PlayerSetup";
import { AnalysisPanel } from "./components/AnalysisPanel";
import { MoveList } from "./components/MoveList";
import { ReviewChart } from "./components/ReviewChart";
import { VARIANTS, type VariantId, type VariantUI } from "./variants";

/** 盤の1マスの大きさ。画面が狭いときは小さくする */
function useCellSize(v: VariantUI): number {
  const calc = () => v.cols <= 3
    ? Math.max(56, Math.min(96, Math.floor((window.innerWidth - 56) / 3.4)))
    : Math.max(44, Math.min(76, Math.floor((window.innerWidth - 56) / 5.6)));
  const [cell, setCell] = useState(calc);
  useEffect(() => {
    setCell(calc());
    const f = () => setCell(calc());
    window.addEventListener("resize", f);
    return () => window.removeEventListener("resize", f);
  }, [v]); // eslint-disable-line react-hooks/exhaustive-deps
  return cell;
}

/** 対局者の表示名（例: 「人」「AlphaBeta（深さ6）」「手加減AI（70%）」） */
function playerLabel(p: PlayerState, agents: AgentSpec[]): string {
  if (p.type === "human") return "人";
  const label = agents.find((a) => a.kind === p.kind)?.label ?? p.name;
  const prm = p.params ?? {};
  if (p.kind === "alphabeta" && Number(prm.time_limit) > 0) return `${label}（${prm.time_limit}秒）`;
  if ((p.kind === "alphabeta" || p.kind === "minimax") && prm.depth) return `${label}（深さ${prm.depth}）`;
  if (p.kind === "teacher" && prm.accuracy !== undefined) return `${label}（${Math.round(Number(prm.accuracy) * 100)}%・深さ${prm.depth ?? 3}）`;
  return label;
}

const defaultSetup = (v: VariantId): Record<Side, PlayerSpec> => ({
  sente: { type: "human" },
  gote: { type: "ai", kind: "alphabeta", params: { depth: v === "kyoto" ? 4 : 6, time_limit: 0 } },
});

const initialVariant = (): VariantId => (location.hash === "#kyoto" ? "kyoto" : "dobutsu");

export default function App() {
  const [variantId, setVariantId] = useState<VariantId>(initialVariant);
  const variant = VARIANTS[variantId];
  const [agents, setAgents] = useState<AgentSpec[]>([]);
  const [status, setStatus] = useState<ServerStatus | null>(null);
  const [setup, setSetup] = useState(() => defaultSetup(initialVariant()));
  const [aiDelay, setAiDelay] = useState(0.6);
  const [game, setGame] = useState<GameState | null>(null);
  const [viewPly, setViewPly] = useState(0);
  const [selection, setSelection] = useState<Selection>(null);
  const [flipped, setFlipped] = useState(false);
  const [showDirections, setShowDirections] = useState(true);
  const [showAnalysis, setShowAnalysis] = useState(true);
  const [depth, setDepth] = useState(() => (initialVariant() === "kyoto" ? 3 : 6));
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [review, setReview] = useState<Review | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [hint, setHint] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const followLatest = useRef(true);
  const cell = useCellSize(variant);
  useEffect(() => { document.title = `${variant.title} AI Lab`; }, [variant]);

  // ---------- サーバーの情報 ----------
  const refreshAgents = useCallback(() => {
    api.agents(variantId).then(setAgents).catch((e) => setError(String(e)));
    api.status().then(setStatus).catch(() => {});
  }, [variantId]);

  const switchVariant = (v: VariantId) => {
    if (v === variantId) return;
    history.replaceState(null, "", v === "kyoto" ? "#kyoto" : location.pathname + location.search);
    setVariantId(v);
    currentId.current = null;
    setGame(null);
    setAnalysis(null);
    setReview(null);
    setSelection(null);
    setHint(false);
    setFlipped(false);
    setSetup(defaultSetup(v));
    setDepth(v === "kyoto" ? 3 : 6);
    setError(null);
  };
  useEffect(refreshAgents, [refreshAgents]);
  useEffect(() => {
    if (status?.perfect !== "loading") return;
    const t = window.setInterval(() => api.status().then(setStatus), 1500);
    return () => window.clearInterval(t);
  }, [status?.perfect]);

  // ---------- 対局の状態を受け取る ----------
  // 今の対局の id。前の対局から遅れて届いた状態で、新しい対局の表示を上書きしないようにする
  const currentId = useRef<string | null>(null);
  const applyState = useCallback((s: GameState) => {
    if (currentId.current !== null && s.id !== currentId.current) return;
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
    const s = await api.newGame(setup.sente, setup.gote, aiDelay, undefined, variantId);
    currentId.current = s.id;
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
    return atLatest ? game.position : parseSfen(game.positions[viewPly], variant);
  }, [game, viewPly, atLatest, variant]);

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
    let cancelled = false;
    api.review(game.id).then((r) => !cancelled && setReview(r)).catch(() => {});
    return () => { cancelled = true; };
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
    const [r, c] = [Number(sq[1]) - 1, "ABCDE".indexOf(sq[0])];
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
        <h1>{variant.icon} {variant.title} AI Lab</h1>
        <nav className="game-tabs">
          {(Object.keys(VARIANTS) as VariantId[]).map((id) => (
            <button key={id} className={id === variantId ? "active" : ""} onClick={() => switchVariant(id)}>
              {VARIANTS[id].title}
            </button>
          ))}
        </nav>
        {variant.usesPerfectTable && backendInfo.mode === "browser" && !backendInfo.perfectOnline && (
          <span className="muted small">完全解析のAIと解析は、ローカル版で使えます</span>
        )}
        {variant.usesPerfectTable && backendInfo.mode === "server" && status && status.perfect !== "ready" && (
          <span className="notice small">
            {{ loading: "完全解析の表を読み込み中…", missing: "完全解析の表がありません（uv run dobutsu-solve で作れます）", error: "完全解析の表を読み込めませんでした" }[status.perfect]}
          </span>
        )}
        <a className="header-link small" href="https://github.com/SHIKINAMl/dobutsu-shogi-ai" target="_blank" rel="noreferrer">GitHub</a>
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
          {game && <MoveList variant={variant} game={game} review={review} viewPly={viewPly} onSelect={selectPly} />}
        </section>

        <section className="center">
          {game && position ? (
            <>
              <div className="status-line">
                {game.result !== "ongoing" ? (
                  <span className="result">{resultText(game.result, game.end_reason)}</span>
                ) : (
                  <span>
                    <b>{game.position.side_to_move === "sente" ? "▲" : "△"}{SIDE_NAME[game.position.side_to_move]}の番</b>
                    <span className="muted">・{playerLabel(game.players[game.position.side_to_move], agents)}</span>
                    {humanToMove && atLatest && !game.thinking && <span className="muted">　駒をクリックして指してください</span>}
                    {game.thinking && <span className="thinking">　考え中…</span>}
                    {game.paused && <span className="muted">　一時停止中</span>}
                  </span>
                )}
                {!atLatest && <span className="badge gray">{viewPly}手目を表示中</span>}
                {game.repetition_warning && atLatest && <span className="badge red">千日手に注意：次に同じ局面を作ると負け</span>}
                {game.position.in_check && atLatest && game.result === "ongoing" && <span className="badge red">王手</span>}
              </div>
              <Board variant={variant} position={position} flipped={flipped} selection={selection} targets={targets}
                lastMove={lastMove} highlight={highlight} showDirections={showDirections}
                interactive={interactive} onSquareClick={onSquareClick} onHandClick={onHandClick} cell={cell} />
              <div className="row controls">
                <button onClick={() => run(() => api.undo(game.id))} disabled={game.ply === 0}>待った</button>
                {bothAi && game.result === "ongoing" && (
                  <button onClick={() => run(() => api.pause(game.id, !game.paused))}>{game.paused ? "再開" : "一時停止"}</button>
                )}
                <button onClick={() => setHint(!hint)} disabled={!showAnalysis}>{hint ? "ヒントを消す" : "ヒント"}</button>
                <button onClick={() => setFlipped(!flipped)}>盤を反転</button>
                <label className="row small"><input type="checkbox" checked={showDirections} onChange={(e) => setShowDirections(e.target.checked)} />動ける方向</label>
                <label className="row small"><input type="checkbox" checked={showAnalysis} onChange={(e) => setShowAnalysis(e.target.checked)} />解析を表示</label>
              </div>
              {selection && targets.length > 0 && <p className="muted small">緑の印のマスをクリックすると、そこに{selection.kind === "hand" ? "打ち" : "動かし"}ます。</p>}
              {lastInfo && lastInfo.nodes ? (
                <p className="muted small ai-info">
                  {viewPly}手目のAIの読み：{lastInfo.depth ? `深さ${lastInfo.depth}・` : ""}{lastInfo.nodes.toLocaleString()}局面
                  {lastInfo.seconds != null ? `・${lastInfo.seconds.toFixed(2)}秒` : ""}（評価値 {scoreText(lastInfo.score)}）
                  {lastInfo.win_in ? `・${lastInfo.win_in}手で勝ちを読み切り` : ""}
                </p>
              ) : null}
              {lastInfo?.comment ? <p className="muted small ai-info">{viewPly}手目のAIのひとこと：「{lastInfo.comment}」</p> : null}
              {game.error && <p className="error">{game.error}</p>}
            </>
          ) : (
            <div className="welcome">
              <h2>{variant.welcome.heading}</h2>
              <p>{variant.welcome.intro}</p>
              <h3>ルール</h3>
              <ul>
                {variant.welcome.rules.map((r) => <li key={r}>{r}</li>)}
              </ul>
            </div>
          )}
          {error && <p className="error">{error}</p>}
        </section>

        <section className="right">
          {game && position && showAnalysis && (
            <AnalysisPanel variant={variant} analysis={analysis?.ply === viewPly ? analysis : null} loading={analysisLoading} position={position} depth={depth}
              onDepth={(d) => setDepth(Math.max(1, Math.min(variantId === "kyoto" ? 6 : 12, d || 1)))} onHover={setHover} />
          )}
          {game && showAnalysis && variant.usesPerfectTable && <ReviewChart review={review} viewPly={viewPly} onSelect={selectPly} />}
        </section>
      </main>
    </div>
  );
}
