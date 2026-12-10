// ゲームの種類（動物将棋・京都将棋）ごとの表示の違い。盤の大きさ、駒の見た目と動き、持ち駒、ルールの説明など

export type VariantId = "dobutsu" | "kyoto";

type Dir = [number, number]; // 先手から見た [dRow, dCol]。dRow=-1 が前

export interface PieceDef {
  name: string;   // 駒の名前
  label: string;  // 盤に描く文字（絵文字か漢字）
  dirs: Dir[];    // 1マス（桂は2マス先）動ける向き
  slides?: Dir[]; // どこまでも進める向き（飛び駒）
  back?: string;  // 動くと裏返る面（京都将棋）
}

export interface VariantUI {
  id: VariantId;
  title: string;
  icon: string;
  rows: number;
  cols: number;
  kanji: boolean;                               // 駒を漢字で描く
  pieces: Record<string, PieceDef>;
  handKinds: { kind: string; faces: string[] }[]; // 持ち駒の組と、打てる面（表示順）
  zones: boolean;                               // 最奥の段に色をつける（動物将棋のトライ・成り）
  promotes?: (piece: string, sente: boolean, toRow: number) => boolean;
  usesPerfectTable: boolean;
  welcome: { heading: string; intro: string; rules: string[] };
}

const ALL: Dir[] = [[-1, -1], [-1, 0], [-1, 1], [0, -1], [0, 1], [1, -1], [1, 0], [1, 1]];
const GOLD: Dir[] = [[-1, -1], [-1, 0], [-1, 1], [0, -1], [0, 1], [1, 0]];
const SILVER: Dir[] = [[-1, -1], [-1, 0], [-1, 1], [1, -1], [1, 1]];
const ORTHO: Dir[] = [[-1, 0], [1, 0], [0, -1], [0, 1]];
const DIAG: Dir[] = [[-1, -1], [-1, 1], [1, -1], [1, 1]];

export const DOBUTSU: VariantUI = {
  id: "dobutsu",
  title: "動物将棋",
  icon: "🦁",
  rows: 4,
  cols: 3,
  kanji: false,
  pieces: {
    L: { name: "ライオン", label: "🦁", dirs: ALL },
    E: { name: "ぞう", label: "🐘", dirs: DIAG },
    G: { name: "きりん", label: "🦒", dirs: ORTHO },
    C: { name: "ひよこ", label: "🐤", dirs: [[-1, 0]] },
    H: { name: "にわとり", label: "🐔", dirs: GOLD },
  },
  handKinds: [{ kind: "E", faces: ["E"] }, { kind: "G", faces: ["G"] }, { kind: "C", faces: ["C"] }],
  zones: true,
  promotes: (piece, sente, toRow) => piece === "C" && toRow === (sente ? 0 : 3),
  usesPerfectTable: true,
  welcome: {
    heading: "動物将棋のAIと対局・解析できます",
    intro: "「対局の設定」で先手・後手を「人」か「AI」に決めて、「新しい対局」を押してください。AI同士の対局を観戦したり、1手ごとに「この手で勝てるか」を確かめたりできます。",
    rules: [
      "ライオンを取るか、ライオンが相手の陣地（いちばん奥の段）に入って次の手番まで取られなければ勝ち。",
      "駒は、駒の縁にある点の方向へ1マス動けます。",
      "取った駒は自分の持ち駒になり、空いたマスに打てます。",
      "ひよこは相手の陣地に入ると、にわとりになります。",
      "同じ局面を3回目に作った側が負け（千日手）。",
    ],
  },
};

export const KYOTO: VariantUI = {
  id: "kyoto",
  title: "京都将棋",
  icon: "☗",
  rows: 5,
  cols: 5,
  kanji: true,
  pieces: {
    K: { name: "玉", label: "玉", dirs: ALL },
    P: { name: "歩", label: "歩", dirs: [[-1, 0]], back: "R" },
    R: { name: "飛", label: "飛", dirs: [], slides: ORTHO, back: "P" },
    T: { name: "と", label: "と", dirs: GOLD, back: "L" },
    L: { name: "香", label: "香", dirs: [], slides: [[-1, 0]], back: "T" },
    S: { name: "銀", label: "銀", dirs: SILVER, back: "B" },
    B: { name: "角", label: "角", dirs: [], slides: DIAG, back: "S" },
    G: { name: "金", label: "金", dirs: GOLD, back: "N" },
    N: { name: "桂", label: "桂", dirs: [[-2, -1], [-2, 1]], back: "G" },
  },
  handKinds: [
    { kind: "P", faces: ["P", "R"] },
    { kind: "S", faces: ["S", "B"] },
    { kind: "G", faces: ["G", "N"] },
    { kind: "T", faces: ["T", "L"] },
  ],
  zones: false,
  usesPerfectTable: false,
  welcome: {
    heading: "京都将棋のAIと対局できます",
    intro: "5×5マスの小さな将棋です。玉以外の駒は、動くたびに必ず裏返ります（歩⇔飛・と⇔香・銀⇔角・金⇔桂）。「対局の設定」で先手・後手を決めて、「新しい対局」を押してください。",
    rules: [
      "相手の玉を詰ませたら勝ち（動かせる手がなくなった側の負け）。王手を放っておく手は指せません。",
      "玉以外の駒は、動くたびに裏返ります。駒の下の小さな文字が、次に裏返る面です。",
      "取った駒は持ち駒になり、どちらの面でも好きな空きマスに打てます（二歩・打ち歩詰めの禁止はありません）。",
      "同じ局面を3回目に作った側が負け（千日手）。",
    ],
  },
};

export const VARIANTS: Record<VariantId, VariantUI> = { dobutsu: DOBUTSU, kyoto: KYOTO };
