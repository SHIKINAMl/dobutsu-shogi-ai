// LLM（言語モデル）に指し手を選ばせる AI（ブラウザ版）。python/dobutsu/agents/llm.py と同じ問い方をする。
//
// Claude の API を、使う人が入れた自分の API キーで、ブラウザから直接呼ぶ（料金はキーの持ち主にかかる）。
// キーはこのブラウザの localStorage にだけ保存し、Anthropic の API 以外には送らない。
// 答えの形は JSON Schema で縛り、手は「指せる手の一覧」からしか選べないようにする。
// （公式の SDK を使わず fetch で呼ぶのは、この PC に Node.js がなく、package-lock.json を更新できないため）

const KEY_STORAGE = "dobutsu.anthropicApiKey";
const MODELS = { cheap: "claude-haiku-5-5", smart: "claude-sonnet-5-5" };

const LEGEND: Record<string, string> = {
  dobutsu: "L ライオン（全方向に1マス）、E ぞう（斜めに1マス）、G きりん（縦横に1マス）、C ひよこ（前に1マス）、H にわとり（ひよこが成った駒。斜め後ろ以外に1マス）",
  kyoto: "K 玉、P 歩、R 飛、T と、L 香、S 銀、B 角、G 金、N 桂。京都将棋では、玉以外の駒は動かすたびに裏返る（歩⇔飛、と⇔香、銀⇔角、金⇔桂）",
};
const RULES: Record<string, string> = {
  dobutsu: "どうぶつしょうぎ（3×4マス）。相手のライオンを取るか、自分のライオンが相手の陣地（いちばん奥の段）に入って次の手番まで取られなければ勝ち。取った駒は持ち駒になり、空いたマスに打てる。",
  kyoto: "京都将棋（5×5マス）。相手の玉を詰ませると勝ち。取った駒は持ち駒になり、好きな面で打てる。",
};

function buildPrompt(game: string, sfen: string, legal: string[]): { system: string; user: string } {
  const system = "あなたは将棋の一種のゲームを指すプレイヤーです。与えられた局面で、指せる手の一覧から最も良いと思う1手を選び、理由を日本語40字以内で答えてください。";
  const user = `ゲーム：${RULES[game]}\n駒：${LEGEND[game]}\n`
    + "局面（SFEN）：盤は上の段から順に「/」で区切る。数字は空きマスの数。大文字が先手（下側）、小文字が後手（上側）。その後ろは手番（b 先手・w 後手）と持ち駒。\n"
    + `${sfen}\n`
    + "マスは列 A,B,C,…（左から）と段 1,2,…（上から）で表す。手は「B3B2」（B3 の駒を B2 へ）、「C*B2」（持ち駒 C を B2 に打つ）の形。\n"
    + `指せる手：${legal.join(", ")}`;
  return { system, user };
}

/** 保存したキーを返す。なければ入力してもらう（キャンセルなら null） */
function apiKey(): string | null {
  let key = localStorage.getItem(KEY_STORAGE);
  if (!key) {
    key = window.prompt(
      "LLM の AI は、あなた自身の Claude の API キーで動きます（1手ごとに料金がかかり、キーの持ち主に請求されます）。\n"
      + "キーはこのブラウザにだけ保存し、Anthropic の API 以外には送りません。\n"
      + "使いすぎを防ぐため、Claude Console で月の使用上限を設定しておくことをおすすめします。\n\nAPI キー：")?.trim() ?? null;
    if (!key) return null;
    localStorage.setItem(KEY_STORAGE, key);
  }
  return key;
}

/** 保存したキーを消す */
export function forgetLlmKey(): void {
  localStorage.removeItem(KEY_STORAGE);
}

export async function llmThink(game: string, sfen: string, legal: string[], smart: boolean):
    Promise<{ move?: string; comment?: string; error?: string; seconds: number }> {
  const t0 = performance.now();
  const key = apiKey();
  if (!key) return { error: "API キーが入力されていません", seconds: 0 };
  const { system, user } = buildPrompt(game, sfen, legal);
  const res = await fetch("https://api.anthropic.com/v1/messages", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "x-api-key": key,
      "anthropic-version": "2023-06-01",
      "anthropic-dangerous-direct-browser-access": "true", // ブラウザから直接呼ぶ（キーは使う人自身のもの）
    },
    body: JSON.stringify({
      model: smart ? MODELS.smart : MODELS.cheap,
      max_tokens: 2048,
      system,
      output_config: {
        effort: "low",
        format: {
          type: "json_schema",
          schema: {
            type: "object",
            properties: { move: { type: "string", enum: legal }, reason: { type: "string" } },
            required: ["move", "reason"], additionalProperties: false,
          },
        },
      },
      messages: [{ role: "user", content: user }],
    }),
  });
  const seconds = (performance.now() - t0) / 1000;
  if (res.status === 401) {
    forgetLlmKey(); // 次の手でもう一度入力してもらう
    return { error: "API キーが正しくありません（もう一度入力してください）", seconds };
  }
  if (!res.ok) return { error: `API のエラー（${res.status}）: ${(await res.text()).slice(0, 200)}`, seconds };
  const data = await res.json() as { stop_reason?: string; content?: { type: string; text?: string }[] };
  if (data.stop_reason === "refusal") return { error: "LLM が答えませんでした", seconds };
  const text = data.content?.find((b) => b.type === "text")?.text;
  try {
    const ans = JSON.parse(text ?? "") as { move?: string; reason?: string };
    if (!ans.move || !legal.includes(ans.move)) return { error: `LLM が指せない手を答えました: ${ans.move}`, seconds };
    return { move: ans.move, comment: (ans.reason ?? "").slice(0, 80), seconds };
  } catch {
    return { error: "LLM の答えを読めませんでした", seconds };
  }
}
