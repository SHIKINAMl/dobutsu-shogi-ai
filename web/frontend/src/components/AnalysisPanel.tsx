import { useState } from "react";
import type { Analysis, PerfectJson, PositionJson } from "../types";
import { SIDE_NAME, moveLabel, scoreText } from "../shogi";
import type { VariantUI } from "../variants";

interface Props {
  variant: VariantUI;
  analysis: Analysis | null;
  loading: boolean;
  position: PositionJson;
  depth: number;
  onDepth: (d: number) => void;
  onHover: (move: string | null) => void;
}

/** 手を指したあとの結果（指した側から見て）の短い表示 */
function Outcome({ v }: { v: PerfectJson | null }) {
  if (!v || v.outcome === "not_in_table") return <span className="badge gray">—</span>;
  if (v.outcome === "unknown") return <span className="badge gray">決着しない</span>;
  return v.outcome === "win"
    ? <span className="badge green">勝ち・{v.distance}手</span>
    : <span className="badge red">負け・{v.distance}手</span>;
}

/** 今の局面の結論（手番側から見て） */
function Verdict({ v, side }: { v: PerfectJson; side: string }) {
  if (v.outcome === "win") return <p className="verdict win"><b>{side}の勝ち</b>　最善を尽くせば {v.distance}手で勝てます</p>;
  if (v.outcome === "loss") return <p className="verdict loss"><b>{side}の負け</b>　相手が最善を尽くすと {v.distance}手で負けます</p>;
  if (v.outcome === "unknown") return <p className="verdict even"><b>互角</b>　どちらも勝ちに持ち込めない局面です</p>;
  return null;
}

/** 今の局面の解析: 完全解析の結論と、合法手それぞれを指したときの結果 */
export function AnalysisPanel({ variant, analysis, loading, position, depth, onDepth, onHover }: Props) {
  const [showScores, setShowScores] = useState(false);
  const side = SIDE_NAME[position.side_to_move];
  const perfect = !!analysis?.perfect_available;
  const scores = showScores || (analysis && !perfect);

  return (
    <div className="panel">
      <h3>局面の解析</h3>
      {position.status !== "ongoing" ? <p className="muted">対局は終わっています。</p> : (
        <>
          {analysis?.position && <Verdict v={analysis.position} side={side} />}
          {analysis && !perfect && variant.usesPerfectTable && (
            <p className="muted small">完全解析の表がないので、探索AI（AlphaBeta）の評価値だけを表示しています。</p>
          )}
          <p className="muted small guide">
            {perfect ? `${side}の各手を指したあとの結果です（互いに最善を尽くした場合の勝ち負けと、決着までの手数）。`
              : `${side}の各手の評価値です（プラスほど${side}が有利）。`}
            行にマウスを乗せると盤に矢印が出ます。
          </p>
          <table className="moves-table">
            <thead>
              <tr>
                <th>手</th>
                {perfect && <th>結果</th>}
                {scores && <th className="num" title={`探索AI（AlphaBeta）の評価値。${side}から見て`}>評価値</th>}
              </tr>
            </thead>
            <tbody className={loading ? "loading" : ""}>
              {analysis?.moves.map((m) => {
                const label = moveLabel(m.move, position, variant);
                return (
                  <tr key={m.move} className={m.best ? "best" : ""}
                    onMouseEnter={() => onHover(m.move)} onMouseLeave={() => onHover(null)}>
                    <td>
                      <span className="move-emoji">{label.emoji}</span>{label.text}
                      {m.best && <span className="badge best">最善</span>}
                      {m.repetition_loss && <span className="badge red">千日手で負け</span>}
                    </td>
                    {perfect && <td><Outcome v={m.perfect} /></td>}
                    {scores && <td className="num">{scoreText(m.search_score)}</td>}
                  </tr>
                );
              })}
            </tbody>
          </table>
          {perfect && (
            <div className="row small analysis-options">
              <label className="row"><input type="checkbox" checked={showScores} onChange={(e) => setShowScores(e.target.checked)} />探索AIの評価値も表示</label>
              {showScores && (
                <label className="row">深さ
                  <input type="number" min={1} max={12} value={depth} onChange={(e) => onDepth(Number(e.target.value))} />
                </label>
              )}
            </div>
          )}
          {!perfect && analysis && (
            <label className="row small analysis-options">探索の深さ
              <input type="number" min={1} max={12} value={depth} onChange={(e) => onDepth(Number(e.target.value))} />
            </label>
          )}
        </>
      )}
    </div>
  );
}
