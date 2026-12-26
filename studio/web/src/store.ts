import { ref, computed } from "vue";
export type Row = Record<string, any>;
export const batches = ref<Row[]>([]),
  prefs = ref<Row>({ templates: [] }),
  selected = ref(localStorage.lcqaBatch || ""),
  sync = ref(0),
  online = ref(false),
  note = ref(""),
  error = ref(false),
  tick = ref(0);
export const active = computed(
  () => batches.value.find((x) => x.id === selected.value) || batches.value[0],
);
let timeout: number;
export function flash(text: string, err = false) {
  note.value = text;
  error.value = err;
  clearTimeout(timeout);
  timeout = window.setTimeout(() => (note.value = ""), 5200);
}
export async function api(
  path: string,
  data?: any,
  method = "POST",
  id = "",
): Promise<any> {
  const opt: RequestInit = {
    headers: { "X-LCQA": "web", ...(id ? { "Idempotency-Key": id } : {}) },
  };
  if (data !== undefined) {
    opt.method = method;
    if (data instanceof FormData) opt.body = data;
    else {
      opt.headers = { ...opt.headers, "Content-Type": "application/json" };
      opt.body = JSON.stringify(data);
    }
  }
  const r = await fetch("/api/" + path, opt);
  if (!r.ok) {
    if (r.status === 401 && path !== "login") location.reload();
    const msg = await r.json().catch(() => ({}));
    throw Error(msg.detail || "请求失败 · " + r.status);
  }
  return r.json();
}
export const labels: Record<string, string> = {
  running: "生产中",
  empty: "无新增材料",
  staged: "阶段完成",
  paused: "已暂停",
  completed: "已完成",
  cancelled: "已停止",
  collect: "采集材料",
  audit: "材料审核",
  write: "出题校验",
  judge: "作答与判分",
  review: "零分复验",
  ablate: "消融对照",
  done: "已入库",
  disputed: "争议隔离",
  rejected: "未通过",
  failed: "技术失败",
  borderline: "临界 4/8",
  revoked: "已打回",
  held_collect: "已组包",
  held_write: "已出题",
  held_judge: "已判分",
  web: "联网采集",
  local: "本地材料",
  demo: "离线回放",
  target: "按成品数量",
  fixed: "按材料包数量",
  continuous: "持续生产",
  short: "短答案",
  choice: "选择题",
  auto: "自动题型",
  parse: "需求解析",
  search: "联网检索",
  writer: "出题",
  exam: "独立评测",
  ok: "成功",
  error: "调用失败",
  interrupted: "请求中断",
};
export const label = (k: string) => labels[k] || k;
export const stops = {
  collect: "仅采集",
  write: "仅出题",
  judge: "运行至判分",
  done: "完整生产",
};
export const roles = [
  "parse",
  "search",
  "audit",
  "writer",
  "exam",
  "judge",
  "review",
];
export const steps = ["collect", "audit", "write", "judge", "review", "ablate"];
export const time = (v: string) =>
  new Date(v).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
export const money = (n: number | null) =>
  n == null ? "未定价" : "¥" + n.toFixed(n > 0 && n < 0.01 ? 4 : 2);
export const progress = (b: Row) =>
  b.cfg.mode === "fixed"
    ? Object.entries(b.counts).reduce(
        (acc, [k, n]) =>
          acc + (steps.includes(k) || k === "empty" ? 0 : Number(n)),
        0,
      )
    : b.counts[b.cfg.stop === "done" ? "done" : "held_" + b.cfg.stop] || 0;
export const target = (b: Row) =>
  b.cfg.mode === "continuous" ? "持续" : b.cfg.target;
export const percent = (b: Row) =>
  b.cfg.mode === "continuous"
    ? 0
    : Math.min(100, (100 * progress(b)) / b.cfg.target);
export function choose(id: string) {
  selected.value = id;
  localStorage.lcqaBatch = id;
}
export async function refresh() {
  batches.value = await api("batches");
  sync.value = Date.now();
  tick.value++;
}
export function subscribe() {
  const es = new EventSource("/api/events");
  es.onmessage = async (e) => {
    online.value = JSON.parse(e.data).worker;
    await refresh();
  };
  es.onerror = () => {
    online.value = false;
  };
  return es;
}
let pending = Promise.resolve();
export function savePrefs() {
  const body = JSON.parse(JSON.stringify(prefs.value));
  pending = pending.catch(() => {}).then(() => api("prefs", body, "PUT"));
  return pending;
}
export function clone(v: any) {
  return JSON.parse(JSON.stringify(v));
}

export const uid = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(16)), (v) =>
    v.toString(16).padStart(2, "0"),
  ).join("");
