import type { Review } from "../types";
import { SIDE_NAME } from "../shogi";

interface Props {
  review: Review | null;
  viewPly: number;
  onSelect: (ply: number) => void;
}

/**
 * 形勢グラフ（完全解析）。先手の勝ちを上、後手の勝ちを下に描く。
 * 決着が近いほど端に寄せる（高さ = 1 - 手数/最大手数）。
 */
export function ReviewChart({ review, viewPly, onSelect }: Props) {
  if (!review) return null;
  if (!review.available) {
    return <div className="panel"><h3>形勢グラフ</h3><p className="muted small">完全解析の表があると、勝ち負けの推移と悪手を表示します。</p></div>;
  }
  const pts = review.points;
  const W = 520, H = 140, mid = H / 2, pad = 6;
  const n = Math.max(pts.length - 1, 1);
  const maxDist = Math.max(20, ...pts.map((p) => p.distance));
  const y = (p: (typeof pts)[number]) => {
    if (p.outcome === "unknown" || p.outcome === "not_in_table") return mid;
    const h = (mid - pad) * (0.25 + 0.75 * (1 - p.distance / maxDist));
    return p.outcome === "win" ? mid - h : mid + h; // 先手から見た結果
  };
  const x = (i: number) => pad + ((W - 2 * pad) * i) / n;
  const path = pts.map((p, i) => `${i ? "L" : "M"}${x(i)},${y(p)}`).join(" ");

  return (
    <div className="panel">
      <h3>形勢グラフ（完全解析）</h3>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} onClick={(e) => {
        const r = (e.target as SVGElement).closest("svg")!.getBoundingClientRect();
        const i = Math.round(((e.clientX - r.left) / r.width * W - pad) / (W - 2 * pad) * n);
        onSelect(Math.max(0, Math.min(pts.length - 1, i)));
      }}>
        <rect x={0} y={0} width={W} height={mid} className="chart-sente" />
        <rect x={0} y={mid} width={W} height={mid} className="chart-gote" />
        <text x={8} y={16} className="chart-label">先手の勝ち</text>
        <text x={8} y={H - 6} className="chart-label">後手の勝ち</text>
        <line x1={0} x2={W} y1={mid} y2={mid} className="chart-mid" />
        <line x1={x(viewPly)} x2={x(viewPly)} y1={0} y2={H} className="chart-cursor" />
        <path d={path} className="chart-line" />
        {review.mistakes.map((m) => (
          <circle key={m.ply} cx={x(m.ply)} cy={y(pts[m.ply])} r={5} className="chart-mistake" />
        ))}
      </svg>
      {review.mistakes.length === 0 ? <p className="muted small">勝ち負けが入れ替わった手はありません。</p> : (
        <ul className="mistakes">
          {review.mistakes.map((m) => (
            <li key={m.ply} onClick={() => onSelect(m.ply - 1)}>
              <b>{m.ply}手目 {SIDE_NAME[m.mover]} {m.move}</b>：{m.text}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
