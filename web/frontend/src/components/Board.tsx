import type { HandLetter, PieceLetter, PositionJson, Side } from "../types";
import { DIRECTIONS, PIECE_INFO, SIDE_NAME, moveTarget, parseSquare, squareName } from "../shogi";

export type Selection = { kind: "board"; square: string } | { kind: "hand"; piece: HandLetter } | null;

export interface Highlight {
  move: string; // 矢印で示す指し手（解析の最善手など）
  color: string;
}

interface Props {
  position: PositionJson;
  flipped: boolean;
  selection: Selection;
  targets: string[]; // 選んだ駒の行き先
  lastMove: string | null;
  highlight: Highlight | null;
  showDirections: boolean;
  interactive: boolean;
  onSquareClick: (square: string) => void;
  onHandClick: (side: Side, piece: HandLetter) => void;
  cell?: number; // 1マスの大きさ（px）
}

const DEFAULT_CELL = 96;

export function PieceView({ piece, owner, showDirections, size = DEFAULT_CELL - 12 }: {
  piece: PieceLetter; owner: Side; showDirections: boolean; size?: number;
}) {
  const info = PIECE_INFO[piece];
  return (
    <div className={`piece ${owner}`} style={{ width: size, height: size }} title={`${SIDE_NAME[owner]}の${info.name}`}>
      <span className="emoji" style={{ fontSize: size * 0.5 }}>{info.emoji}</span>
      {showDirections && DIRECTIONS[piece].map(([dr, dc]) => (
        <span key={`${dr}${dc}`} className="dir" style={{ top: `${50 + dr * 40}%`, left: `${50 + dc * 40}%` }} />
      ))}
    </div>
  );
}

function Hand({ side, position, selection, interactive, onHandClick, showDirections, size }: {
  side: Side; position: PositionJson; selection: Selection; interactive: boolean;
  onHandClick: Props["onHandClick"]; showDirections: boolean; size: number;
}) {
  const hand = position.hands[side];
  const pieces = (["E", "G", "C"] as HandLetter[]).filter((p) => hand[p] > 0);
  const active = position.side_to_move === side && position.status === "ongoing";
  return (
    <div className={`hand ${side} ${active ? "active" : ""}`}>
      <div className="hand-label">{SIDE_NAME[side]}の持ち駒</div>
      <div className="hand-pieces">
        {pieces.length === 0 && <span className="muted">なし</span>}
        {pieces.map((p) => {
          const selected = selection?.kind === "hand" && selection.piece === p && active;
          return (
            <button key={p} className={`hand-piece ${selected ? "selected" : ""}`}
              disabled={!interactive || !active} onClick={() => onHandClick(side, p)}>
              <PieceView piece={p} owner={side} showDirections={showDirections} size={size} />
              {hand[p] > 1 && <span className="count">×{hand[p]}</span>}
            </button>
          );
        })}
      </div>
    </div>
  );
}

export function Board(props: Props) {
  const { position, flipped, selection, targets, lastMove, highlight, showDirections, interactive } = props;
  const CELL = props.cell ?? DEFAULT_CELL;
  const handSize = Math.round(CELL * 0.58);
  const rows = flipped ? [3, 2, 1, 0] : [0, 1, 2, 3];
  const cols = flipped ? [2, 1, 0] : [0, 1, 2];
  const last = lastMove ? moveTarget(lastMove) : null;

  // 盤上の座標（表示上の位置）
  const center = (sq: string) => {
    const [r, c] = parseSquare(sq);
    const vr = rows.indexOf(r);
    const vc = cols.indexOf(c);
    return [vc * CELL + CELL / 2, vr * CELL + CELL / 2];
  };

  let arrow = null;
  if (highlight) {
    const m = highlight.move;
    const [x2, y2] = center(m.slice(2, 4));
    if (m[1] === "*") {
      arrow = <circle cx={x2} cy={y2} r={CELL * 0.42} fill="none" stroke={highlight.color} strokeWidth={5} opacity={0.8} />;
    } else {
      const [x1, y1] = center(m.slice(0, 2));
      arrow = <line x1={x1} y1={y1} x2={x2} y2={y2} stroke={highlight.color} strokeWidth={8}
        strokeLinecap="round" markerEnd="url(#arrowhead)" opacity={0.75} />;
    }
  }

  return (
    <div className="board-wrap">
      <Hand side={flipped ? "sente" : "gote"} {...{ position, selection, interactive, showDirections }} size={handSize} onHandClick={props.onHandClick} />
      <div className="board-with-coords">
        <div className="coords-top">{cols.map((c) => <span key={c} style={{ width: CELL }}>{"ABC"[c]}</span>)}</div>
        <div className="board-row">
          <div className="board" style={{ width: CELL * 3 + 6, height: CELL * 4 + 6, gridTemplateColumns: `repeat(3, ${CELL}px)`, gridTemplateRows: `repeat(4, ${CELL}px)` }}>
            {rows.map((r) => cols.map((c) => {
              const sq = squareName(r, c);
              const cell = position.board[r][c];
              const isSel = selection?.kind === "board" && selection.square === sq;
              const isTarget = targets.includes(sq);
              const isLast = last && last[0] === r && last[1] === c;
              const zone = r === 0 ? "zone-gote" : r === 3 ? "zone-sente" : "";
              return (
                <div key={sq} className={`square ${zone} ${isSel ? "selected" : ""} ${isLast ? "last" : ""} ${interactive ? "clickable" : ""}`}
                  onClick={() => interactive && props.onSquareClick(sq)}>
                  {cell && <PieceView piece={cell.piece} owner={cell.owner} showDirections={showDirections} size={CELL - 12} />}
                  {isTarget && <span className={cell ? "target capture" : "target"} style={cell ? { width: CELL - 12, height: CELL - 12 } : undefined} />}
                </div>
              );
            }))}
            <svg className="overlay" width={CELL * 3} height={CELL * 4}>
              <defs>
                <marker id="arrowhead" markerWidth="4" markerHeight="4" refX="2.2" refY="2" orient="auto">
                  <path d="M0,0 L4,2 L0,4 z" fill={highlight?.color ?? "#000"} />
                </marker>
              </defs>
              {arrow}
            </svg>
          </div>
          <div className="coords-side">{rows.map((r) => <span key={r} style={{ height: CELL }}>{r + 1}</span>)}</div>
        </div>
      </div>
      <Hand side={flipped ? "gote" : "sente"} {...{ position, selection, interactive, showDirections }} size={handSize} onHandClick={props.onHandClick} />
    </div>
  );
}
