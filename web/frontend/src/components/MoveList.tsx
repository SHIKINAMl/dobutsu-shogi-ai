import { useEffect, useRef } from "react";
import type { GameState } from "../types";
import { scoreText } from "../shogi";

interface Props {
  game: GameState;
  viewPly: number;
  onSelect: (ply: number) => void;
}

/** 棋譜。クリックするとその局面を表示する（対局そのものは戻さない） */
export function MoveList({ game, viewPly, onSelect }: Props) {
  const ref = useRef<HTMLOListElement>(null);
  useEffect(() => {
    ref.current?.querySelector(".current")?.scrollIntoView({ block: "nearest" });
  }, [viewPly, game.ply]);

  return (
    <div className="panel">
      <h3>棋譜</h3>
      <ol className="move-list" ref={ref}>
        <li className={viewPly === 0 ? "current" : ""} onClick={() => onSelect(0)}>
          <span className="ply">0</span> 開始局面
        </li>
        {game.moves.map((m, i) => {
          const info = game.ai_info[i];
          const side = i % 2 === 0 ? "▲" : "△";
          return (
            <li key={i} className={viewPly === i + 1 ? "current" : ""} onClick={() => onSelect(i + 1)}>
              <span className="ply">{i + 1}</span> {side}{m}
              {info && <span className="muted small"> {scoreText(info.score)}{info.depth ? ` / 深さ${info.depth}` : ""}</span>}
            </li>
          );
        })}
      </ol>
      <div className="row">
        <button onClick={() => onSelect(0)} disabled={viewPly === 0}>⏮</button>
        <button onClick={() => onSelect(Math.max(0, viewPly - 1))} disabled={viewPly === 0}>◀</button>
        <button onClick={() => onSelect(Math.min(game.ply, viewPly + 1))} disabled={viewPly === game.ply}>▶</button>
        <button onClick={() => onSelect(game.ply)} disabled={viewPly === game.ply}>⏭</button>
      </div>
    </div>
  );
}
