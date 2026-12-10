import type { AgentSpec, Analysis, GameState, PlayerSpec, Review, ServerStatus } from "../types";

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* 本文が JSON でない */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const backendInfo: { mode: "server" | "browser"; perfectOnline: boolean } = { mode: "server", perfectOnline: false };

export const api = {
  status: () => request<ServerStatus>("GET", "/api/status"),
  agents: (variant: string = "dobutsu") => request<AgentSpec[]>("GET", `/api/agents?variant=${variant}`),
  newGame: (sente: PlayerSpec, gote: PlayerSpec, aiDelay: number, start?: string, variant: string = "dobutsu") =>
    request<GameState>("POST", "/api/games", { variant, sente, gote, ai_delay: aiDelay, start: start || null }),
  move: (id: string, move: string) => request<GameState>("POST", `/api/games/${id}/moves`, { move }),
  undo: (id: string, plies?: number) => request<GameState>("POST", `/api/games/${id}/undo`, { plies: plies ?? null }),
  setPlayers: (id: string, players: { sente?: PlayerSpec; gote?: PlayerSpec }) =>
    request<GameState>("POST", `/api/games/${id}/players`, players),
  pause: (id: string, paused: boolean) => request<GameState>("POST", `/api/games/${id}/pause`, { paused }),
  analysis: (id: string, ply: number, depth: number) =>
    request<Analysis>("GET", `/api/games/${id}/analysis?ply=${ply}&depth=${depth}`),
  review: (id: string) => request<Review>("GET", `/api/games/${id}/review`),
};

/** 対局の状態を WebSocket で受け取る。切れたら自動でつなぎ直す。 */
export function subscribe(id: string, onState: (s: GameState) => void): () => void {
  let ws: WebSocket | null = null;
  let closed = false;
  let timer: number | undefined;
  const connect = () => {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws/games/${id}`);
    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.type === "state") onState(msg.state);
    };
    ws.onclose = (ev) => {
      if (!closed && ev.code !== 4404) timer = window.setTimeout(connect, 1000);
    };
  };
  connect();
  return () => {
    closed = true;
    window.clearTimeout(timer);
    ws?.close();
  };
}
