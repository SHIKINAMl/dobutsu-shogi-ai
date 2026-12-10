import type { HandLetter, PieceLetter, PositionJson, Side } from "../types";
import { SIDE_NAME, moveTarget, parseSquare, squareName } from "../shogi";
import type { VariantUI } from "../variants";

export type Selection = { kind: "board"; square: string } | { kind: "hand"; piece: HandLetter } | null;

export interface Highlight {
  move: string; // 矢印で示す指し手（解析の最善手など）
  color: string;
}

interface Props {
  variant: VariantUI;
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

export function PieceView({ variant, piece, owner, showDirections, size = DEFAULT_CELL - 12 }: {
  variant: VariantUI; piece: PieceLetter; owner: Side; showDirections: boolean; size?: number;
}) {
  const info = variant.pieces[piece];
  const back = info.back ? variant.pieces[info.back] : null;
  const label = variant.kanji && piece === "K" && owner === "gote" ? "王" : info.label;
  return (
    <div className={`piece ${owner} ${variant.kanji ? "kanji" : ""}`} style={{ width: size, height: size }}
      title={`${SIDE_NAME[owner]}の${info.name}${back ? `（動くと${back.name}になる）` : ""}`}>
      <span className="emoji" style={{ fontSize: size * (variant.kanji ? 0.46 : 0.5) }}>{label}</span>
      {back && <span className="back" style={{ fontSize: Math.max(9, size * 0.19) }}>{back.label}</span>}
      {showDirections && info.dirs.map(([dr, dc]) => (
        <span key={`${dr}${dc}`} className="dir"
          style={{ top: `${50 + Math.max(-45, Math.min(45, dr * 40))}%`, left: `${50 + dc * (Math.abs(dr) === 2 ? 24 : 40)}%` }} />
      ))}
      {showDirections && info.slides?.map(([dr, dc]) => (
        <span key={`s${dr}${dc}`} className="dir slide"
          style={{ top: `${50 + dr * 40}%`, left: `${50 + dc * 40}%`, transform: `rotate(${Math.atan2(dr, dc)}rad)` }} />
      ))}
    </div>
  );
}

function Hand({ variant, side, position, selection, interactive, onHandClick, showDirections, size }: {
  variant: VariantUI; side: Side; position: PositionJson; selection: Selection; interactive: boolean;
  onHandClick: Props["onHandClick"]; showDirections: boolean; size: number;
}) {
  const hand = position.hands[side];
  const kinds = variant.handKinds.filter((k) => (hand[k.kind] ?? 0) > 0);
  const active = position.side_to_move === side && position.status === "ongoing";
  return (
    <div className={`hand ${side} ${active ? "active" : ""}`}>
      <div className="hand-label">{SIDE_NAME[side]}の持ち駒</div>
      <div className="hand-pieces">
        {kinds.length === 0 && <span className="muted">なし</span>}
        {kinds.map((k) => (
          <span key={k.kind} className={`hand-kind ${k.faces.length > 1 ? "pair" : ""}`}
            title={k.faces.length > 1 ? "どちらの面でも打てます" : undefined}>
            {k.faces.map((f) => {
              const selected = selection?.kind === "hand" && selection.piece === f && active;
              return (
                <button key={f} className={`hand-piece ${selected ? "selected" : ""}`}
                  disabled={!interactive || !active} onClick={() => onHandClick(side, f)}>
                  <PieceView variant={variant} piece={f} owner={side} showDirections={showDirections} size={size} />
                </button>
              );
            })}
            {hand[k.kind] > 1 && <span className="count">×{hand[k.kind]}</span>}
          </span>
        ))}
      </div>
    </div>
  );
}

export function Board(props: Props) {
  const { variant, position, flipped, selection, targets, lastMove, highlight, showDirections, interactive } = props;
  const CELL = props.cell ?? DEFAULT_CELL;
  const handSize = Math.round(CELL * (variant.kanji ? 0.62 : 0.58));
  const R = variant.rows, C = variant.cols;
  const rowsAsc = Array.from({ length: R }, (_, i) => i);
  const colsAsc = Array.from({ length: C }, (_, i) => i);
  const rows = flipped ? [...rowsAsc].reverse() : rowsAsc;
  const cols = flipped ? [...colsAsc].reverse() : colsAsc;
  const last = lastMove ? moveTarget(lastMove) : null;

  // 盤上の座標（表示上の位置）
  const center = (sq: string) => {
    const [r, c] = parseSquare(sq);
    return [cols.indexOf(c) * CELL + CELL / 2, rows.indexOf(r) * CELL + CELL / 2];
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

  const handProps = { variant, position, selection, interactive, showDirections, size: handSize, onHandClick: props.onHandClick };
  return (
    <div className="board-wrap">
      <Hand side={flipped ? "sente" : "gote"} {...handProps} />
      <div className="board-with-coords">
        <div className="coords-top">{cols.map((c) => <span key={c} style={{ width: CELL }}>{"ABCDE"[c]}</span>)}</div>
        <div className="board-row">
          <div className="board" style={{ width: CELL * C + 6, height: CELL * R + 6, gridTemplateColumns: `repeat(${C}, ${CELL}px)`, gridTemplateRows: `repeat(${R}, ${CELL}px)` }}>
            {rows.map((r) => cols.map((c) => {
              const sq = squareName(r, c);
              const cell = position.board[r][c];
              const isSel = selection?.kind === "board" && selection.square === sq;
              const isTarget = targets.includes(sq);
              const isLast = last && last[0] === r && last[1] === c;
              const zone = !variant.zones ? "" : r === 0 ? "zone-gote" : r === R - 1 ? "zone-sente" : "";
              const checked = position.in_check && cell?.piece === "K" && cell.owner === position.side_to_move;
              return (
                <div key={sq} className={`square ${zone} ${isSel ? "selected" : ""} ${isLast ? "last" : ""} ${checked ? "checked" : ""} ${interactive ? "clickable" : ""}`}
                  onClick={() => interactive && props.onSquareClick(sq)}>
                  {cell && <PieceView variant={variant} piece={cell.piece} owner={cell.owner} showDirections={showDirections} size={CELL - 12} />}
                  {isTarget && <span className={cell ? "target capture" : "target"} style={cell ? { width: CELL - 12, height: CELL - 12 } : undefined} />}
                </div>
              );
            }))}
            <svg className="overlay" width={CELL * C} height={CELL * R}>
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
      <Hand side={flipped ? "gote" : "sente"} {...handProps} />
    </div>
  );
}
