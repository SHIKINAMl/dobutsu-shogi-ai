import { useEffect, useMemo, useRef } from "react";
import type { GameState, Review } from "../types";
import { moveLabel, parseSfen } from "../shogi";
import type { VariantUI } from "../variants";

interface Props {
  variant: VariantUI;
  game: GameState;
  review: Review | null;
  viewPly: number;
  onSelect: (ply: number) => void;
}

/** 棋譜。駒の絵と「ひよこ B3→B2」の形で並べる。クリックするとその局面を表示する（対局そのものは戻さない） */
export function MoveList({ variant, game, review, viewPly, onSelect }: Props) {
  const ref = useRef<HTMLOListElement>(null);
  useEffect(() => {
    ref.current?.querySelector(".current")?.scrollIntoView({ block: "nearest" });
  }, [viewPly, game.ply]);

  const labels = useMemo(
    () => game.moves.map((m, i) => moveLabel(m, parseSfen(game.positions[i], variant), variant)),
    [game.moves, game.positions, variant],
  );
  const mistakes = new Map((review?.mistakes ?? []).map((m) => [m.ply, m]));

  return (
    <div className="panel">
      <div className="row space">
        <h3>棋譜</h3>
        <span className="muted small">クリックでその局面へ</span>
      </div>
      <ol className="move-list" ref={ref}>
        <li className={viewPly === 0 ? "current" : ""} onClick={() => onSelect(0)}>
          <span className="ply" />開始局面
        </li>
        {game.moves.map((_, i) => {
          const sente = game.positions[i].split(" ")[1] === "b";
          const mk = mistakes.get(i + 1);
          return (
            <li key={i} className={viewPly === i + 1 ? "current" : ""} onClick={() => onSelect(i + 1)} title={mk?.text}>
              <span className="ply">{i + 1}</span>
              <span className={`mover ${sente ? "sente" : "gote"}`}>{sente ? "▲" : "△"}</span>
              <span className="move-emoji">{labels[i].emoji}</span>
              {labels[i].text}
              {mk && <span className="badge red">{mk.kind === "lost" ? "敗着" : "勝ちを逃す"}</span>}
            </li>
          );
        })}
      </ol>
      <div className="row nav">
        <button onClick={() => onSelect(0)} disabled={viewPly === 0} title="最初">⏮</button>
        <button onClick={() => onSelect(Math.max(0, viewPly - 1))} disabled={viewPly === 0} title="1手戻る">◀</button>
        <button onClick={() => onSelect(Math.min(game.ply, viewPly + 1))} disabled={viewPly === game.ply} title="1手進む">▶</button>
        <button onClick={() => onSelect(game.ply)} disabled={viewPly === game.ply} title="最新">⏭</button>
      </div>
    </div>
  );
}
