import type { AgentSpec, PlayerSpec, Side } from "../types";
import { SIDE_NAME } from "../shogi";

interface Props {
  side: Side;
  value: PlayerSpec;
  agents: AgentSpec[];
  onChange: (v: PlayerSpec) => void;
}

/** 先手・後手それぞれの「人 / AIの種類 / パラメータ」を選ぶ */
export function PlayerSetup({ side, value, agents, onChange }: Props) {
  const selected = value.type === "human" ? "human" : value.kind ?? "";
  const spec = agents.find((a) => a.kind === value.kind);

  const choose = (k: string) => {
    if (k === "human") return onChange({ type: "human" });
    const a = agents.find((x) => x.kind === k)!;
    const params: Record<string, number | boolean> = {};
    a.params.forEach((p) => (params[p.name] = p.default));
    onChange({ type: "ai", kind: k, params });
  };

  return (
    <div className="player-setup">
      <label className="row">
        <span className="side-tag">{SIDE_NAME[side]}</span>
        <select value={selected} onChange={(e) => choose(e.target.value)}>
          <option value="human">人（クリックで指す）</option>
          {agents.map((a) => (
            <option key={a.kind} value={a.kind} disabled={!a.available}>
              {a.label}{a.available ? "" : "（完全解析の表がありません）"}
            </option>
          ))}
        </select>
      </label>
      {spec && <p className="desc">{spec.description}</p>}
      {spec?.params.map((p) => {
        const v = value.params?.[p.name] ?? p.default;
        if (p.type === "bool") {
          return (
            <label key={p.name} className="row param">
              <input type="checkbox" checked={Boolean(v)}
                onChange={(e) => onChange({ ...value, params: { ...value.params, [p.name]: e.target.checked } })} />
              {p.label}
            </label>
          );
        }
        const shown = p.name === "accuracy" ? `${Math.round(Number(v) * 100)}%`
          : p.name === "time_limit" && Number(v) === 0 ? "無制限" : String(v);
        return (
          <label key={p.name} className="row param">
            <span className="param-label">{p.label}</span>
            <input type="range" min={p.min ?? 0} max={p.max ?? 10} step={p.step ?? 1} value={Number(v)}
              onChange={(e) => onChange({ ...value, params: { ...value.params, [p.name]: Number(e.target.value) } })} />
            <span className="param-value">{shown}</span>
          </label>
        );
      })}
    </div>
  );
}
