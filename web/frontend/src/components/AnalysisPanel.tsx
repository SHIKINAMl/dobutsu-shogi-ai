import type { Analysis, PerfectJson, PositionJson } from "../types";
import { SIDE_NAME, describeMove, scoreText } from "../shogi";

interface Props {
  analysis: Analysis | null;
  loading: boolean;
  position: PositionJson;
  depth: number;
  onDepth: (d: number) => void;
  onHover: (move: string | null) => void;
}

function OutcomeBadge({ v }: { v: PerfectJson | null }) {
  if (!v) return <span className="badge gray">-</span>;
  const cls = { win: "green", loss: "red", unknown: "gray", not_in_table: "gray" }[v.outcome];
  const label = { win: `勝ち ${v.distance}手`, loss: `負け ${v.distance}手`, unknown: "引き分け圏", not_in_table: "表にない" }[v.outcome];
  return <span className={`badge ${cls}`}>{label}</span>;
}

/** 今の局面の解析: 完全解析（勝ち負けと手数）と AlphaBeta の評価値を、合法手ごとに並べる */
export function AnalysisPanel({ analysis, loading, position, depth, onDepth, onHover }: Props) {
  const me = SIDE_NAME[position.side_to_move];
  return (
    <div className="panel">
      <div className="row space">
        <h3>局面の解析</h3>
        <label className="row small">
          探索の深さ
          <input type="number" min={1} max={12} value={depth} onChange={(e) => onDepth(Number(e.target.value))} />
        </label>
      </div>
      {position.status !== "ongoing" ? <p className="muted">対局は終わっています。</p> : (
        <>
          {analysis?.position && (
            <p className="verdict">
              {me}から見て <b>{analysis.position.text}</b>
            </p>
          )}
          {analysis && !analysis.perfect_available && (
            <p className="muted small">完全解析の表がないので、AlphaBeta の評価値だけを表示しています。</p>
          )}
          <table className="moves-table">
            <thead>
              <tr><th>手</th><th>完全解析</th><th title="AlphaBeta の評価値（手番側から見て）">評価値</th></tr>
            </thead>
            <tbody className={loading ? "loading" : ""}>
              {analysis?.moves.map((m) => (
                <tr key={m.move} className={m.best ? "best" : ""}
                  onMouseEnter={() => onHover(m.move)} onMouseLeave={() => onHover(null)}>
                  <td>{m.best && "★ "}{describeMove(m.move, position)}{m.repetition_loss && <span className="badge red">千日手</span>}</td>
                  <td><OutcomeBadge v={m.perfect} /></td>
                  <td className="num">{scoreText(m.search_score)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted small">行にマウスを乗せると、盤に矢印で表示します。★は最善手。</p>
        </>
      )}
    </div>
  );
}
