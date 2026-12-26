<script setup lang="ts">
import { ref, watch, computed, onMounted, onUnmounted } from "vue";
import {
  Expand,
  Shrink,
  X,
  Sparkles,
  ArrowRight,
  Play,
  BookmarkPlus,
} from "lucide-vue-next";
import {
  uid,
  api,
  prefs,
  savePrefs,
  clone,
  choose,
  refresh,
  flash,
  label,
  stops,
  type Row,
} from "./store";
const { demo } = defineProps<{ demo: boolean }>();
const emit = defineEmits(["close"]);
const wide = defineModel<boolean>("wide");
const blank = {
  title: "",
  area: "",
  instructions: "",
  lang: "中文",
  minimum: 16000,
  mode: "target",
  target: 10,
  stop: "done",
  source: "web",
  kind: "auto",
  concurrency: 3,
  priority: 2,
  retries: 3,
  prefer: "",
  allow: "",
  deny: "",
  filetype: "不限",
  since: "",
  until: "",
  docs: [],
  rules: {
    license: "must",
    complete: "must",
    unique: "must",
    length: "must",
    cold: "prefer",
    reasoning: "prefer",
    detail: "prefer",
  },
};
const key = demo ? "demoDraft" : "draft";
const v = ref<Row>(
  clone(
    prefs.value[key] ||
      (demo
        ? {
            ...blank,
            title: "离线试跑 · 轨道试验",
            area: "轨道试验",
            target: 4,
            source: "demo",
          }
        : blank),
  ),
);
const docs = ref<Row[]>([]),
  tmpl = ref(""),
  busy = ref(false),
  confirm = ref<HTMLDialogElement>(),
  saved = ref(""),
  editor = ref<HTMLElement>();
let timer = 0,
  id = prefs.value[key + "Id"] || uid();
const names = {
  license: "使用许可",
  complete: "正文完整",
  unique: "重复材料",
  length: "正文长度",
  cold: "冷门程度",
  reasoning: "长文推理价值",
  detail: "细节丰富度",
};
const goal = computed(() =>
  v.value.mode === "fixed" || v.value.stop === "collect"
    ? "材料包数"
    : v.value.stop === "write"
      ? "候选题数"
      : v.value.stop === "judge"
        ? "判分题数"
        : "合格成品数",
);
function persist() {
  clearTimeout(timer);
  prefs.value[key] = clone(v.value);
  prefs.value[key + "Id"] = id;
  saved.value = "正在保存";
  savePrefs()
    .then(() => (saved.value = "草稿已保存"))
    .catch(() => (saved.value = "草稿保存失败"));
}
let launched = false;
watch(
  v,
  () => {
    id = uid();
    prefs.value[key + "Id"] = id;
    prefs.value[key] = clone(v.value);
    saved.value = "正在编辑";
    clearTimeout(timer);
    timer = window.setTimeout(persist, 500);
  },
  { deep: true },
);
onMounted(async () => {
  if (prefs.value[key])
    window.scrollTo(0, Number(sessionStorage[key + "Scroll"] || 0));
  docs.value = (await api("materials")).filter((x) => !x.meta.demo);
  for (const d of editor.value?.querySelectorAll("details") || [])
    d.open = (prefs.value.opened || []).includes(d.id);
});
onUnmounted(() => {
  clearTimeout(timer);
  sessionStorage[key + "Scroll"] = launched ? "0" : String(scrollY);
  if (!launched && (prefs.value[key] || saved.value)) persist();
});
function record() {
  prefs.value.opened = Array.from(
    editor.value?.querySelectorAll("details[open]") || [],
  ).map((x) => x.id);
}
async function parse() {
  busy.value = true;
  try {
    const r = await api("parse", { text: v.value.instructions });
    for (const k of [
      "title",
      "area",
      "lang",
      "minimum",
      "kind",
      "mode",
      "target",
      "budget",
      "prefer",
      "allow",
      "deny",
      "since",
      "until",
    ])
      if (r[k] != null) v.value[k] = r[k];
    flash("已解析，请核对下方配置");
  } finally {
    busy.value = false;
  }
}
function load() {
  if (tmpl.value !== "") {
    v.value = clone(prefs.value.templates[Number(tmpl.value)].data);
    tmpl.value = "";
  }
}
function resetForm() {
  if (window.confirm("清空当前草稿？已保存的模板不受影响。")) {
    v.value = clone(blank);
    sessionStorage[key + "Scroll"] = "0";
  }
}
function saveTemplate() {
  const name = prompt("模板名称", v.value.title || v.value.area);
  if (!name) return;
  prefs.value.templates.push({ name, data: clone(v.value) });
  persist();
}
async function launch() {
  busy.value = true;
  try {
    const r = await api(
      "batches",
      { ...v.value, title: v.value.title.trim() || v.value.area + " · QA" },
      "POST",
      id,
    );
    choose(r.id);
    launched = true;
    prefs.value[key] = null;
    prefs.value[key + "Id"] = null;
    clearTimeout(timer);
    await savePrefs();
    await refresh();
    confirm.value?.close();
    emit("close");
    flash("已启动，关闭浏览器后仍将运行");
  } catch (e) {
    confirm.value?.close();
    throw e;
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <section ref="editor" class="panel pad stack">
    <div class="between">
      <h2>新建批次</h2>
      <div class="row">
        <button v-if="!demo && prefs.draft" class="flat" @click="resetForm">
          清空</button
        ><button class="flat" @click="wide = !wide">
          <Shrink v-if="wide" /><Expand v-else />{{
            wide ? "返回分栏" : "展开编辑"
          }}</button
        ><button class="icon" aria-label="收起草稿" @click="emit('close')">
          <X />
        </button>
      </div>
    </div>
    <div class="warning" v-if="demo">
      离线回放使用内置材料和固定响应，不发起网络请求，不计入正式统计。仅用于验证生产流程。
    </div>
    <template v-else>
      <div class="between">
        <h3>生产要求</h3>
        <select class="fit" v-model="tmpl" aria-label="套用模板" @change="load">
          <option value="">套用模板</option>
          <option v-for="(t, i) in prefs.templates" :value="i">
            {{ t.name }}
          </option>
        </select>
      </div>
      <div class="prompt">
        <textarea
          aria-label="自然语言要求"
          rows="3"
          v-model="v.instructions"
          placeholder="例如，生产 100 条中文航空航天 QA，正文至少 32,000 tokens，预算 200 元。"
        ></textarea
        ><button
          class="soft"
          :disabled="busy || !v.instructions"
          @click="parse"
        >
          <Sparkles />解析到表单
        </button>
      </div>
    </template>
    <form class="stack" @submit.prevent="confirm?.showModal()">
      <div class="grid2">
        <label
          >批次名称<input
            v-model="v.title"
            placeholder="默认使用领域名称" /></label
        ><label
          >研究领域<input
            required
            v-model.trim="v.area"
            placeholder="例如 航空航天"
        /></label>
        <label
          >生产模式<select v-model="v.mode">
            <option
              v-for="m in demo
                ? ['target', 'fixed']
                : ['target', 'fixed', 'continuous']"
              :value="m"
            >
              {{ label(m) }}
            </option>
          </select></label
        >
        <label v-if="v.mode !== 'continuous'"
          >{{ goal
          }}<input
            required
            type="number"
            min="1"
            :max="demo ? 100 : 100000"
            v-model="v.target"
        /></label>
        <template v-if="!demo">
          <label
            >材料来源<select v-model="v.source">
              <option value="web">联网采集</option>
              <option value="local">本地材料</option>
            </select></label
          ><label
            >材料语言<select v-model="v.lang">
              <option>中文</option>
              <option>英文</option>
              <option>不限</option>
            </select></label
          >
          <label
            >正文下限（tokens）<input
              type="number"
              min="1"
              required
              v-model="v.minimum"
          /></label>
          <label
            >费用上限（元）<input
              type="number"
              min=".01"
              step=".01"
              placeholder="不限"
              :value="v.budget"
              @input="
                v.budget =
                  Number(($event.target as HTMLInputElement).value) || null
              " /></label
        ></template>
      </div>
      <section v-if="v.source === 'local'" class="stack">
        <div class="between">
          <b>选择材料</b
          ><router-link to="/materials" class="link">去导入</router-link>
        </div>
        <label v-for="d in docs" class="check"
          ><input type="checkbox" v-model="v.docs" :value="d.id" />{{
            d.name
          }}
          · {{ d.tokens }} tokens</label
        >
      </section>
      <details id="webRules" v-if="v.source === 'web'" @toggle="record">
        <summary>来源规则 <small>默认自主搜索</small></summary>
        <div class="grid2">
          <label
            v-for="(name, k) in {
              prefer: '优先网站',
              allow: '仅允许的网站',
              deny: '排除网站',
            }"
            >{{ name
            }}<input v-model="v[k]" placeholder="多个域名用逗号分隔" /></label
          ><label
            >原文类型<select v-model="v.filetype">
              <option>不限</option>
              <option>PDF</option>
              <option>HTML</option>
            </select></label
          ><label>起始日期<input type="date" v-model="v.since" /></label
          ><label>截止日期<input type="date" v-model="v.until" /></label>
        </div>
      </details>
      <details v-if="!demo" id="audit" @toggle="record">
        <summary>材料审核 <small>规则与评分</small></summary>
        <div class="grid2">
          <label v-for="(n, k) in names"
            >{{ n
            }}<select v-model="v.rules[k]">
              <option value="must">强制满足</option>
              <option value="prefer">优先满足</option>
              <option value="ignore">忽略</option>
            </select></label
          >
        </div>
      </details>
      <details id="advanced" @toggle="record">
        <summary>
          高级设置
          <small
            >{{ stops[v.stop as keyof typeof stops] }} · 并发
            {{ v.concurrency }}</small
          >
        </summary>
        <div class="grid2">
          <label
            >运行至<select v-model="v.stop">
              <option v-for="(s, k) in stops" :value="k">{{ s }}</option>
            </select></label
          >
          <label v-if="!demo"
            >题型<select v-model="v.kind">
              <option v-for="k in ['auto', 'short', 'choice']" :value="k">
                {{ label(k) }}
              </option>
            </select></label
          >
          <label
            >并发数<input
              type="number"
              min="1"
              max="32"
              required
              v-model="v.concurrency"
          /></label>
          <label
            >额外重试次数<input
              type="number"
              min="0"
              max="10"
              required
              v-model="v.retries"
          /></label>
          <label
            v-for="(n, k) in {
              max_calls: '最多模型调用',
              max_packs: '最多材料包',
              minutes: '最长运行分钟数',
            }"
            >{{ n
            }}<input
              type="number"
              min="1"
              placeholder="不限"
              :value="v[k]"
              @input="
                v[k] = Number(($event.target as HTMLInputElement).value) || null
              "
          /></label>
        </div>
      </details>
      <div class="between">
        <small>{{ saved }}</small>
        <div class="row">
          <button v-if="!demo" type="button" @click="saveTemplate">
            <BookmarkPlus />存为模板</button
          ><button class="primary" :disabled="busy">
            核对配置<ArrowRight />
          </button>
        </div>
      </div>
    </form>
    <dialog ref="confirm">
      <div class="stack">
        <h2>确认启动批次</h2>
        <h3>{{ v.title || v.area }}</h3>
        <p>
          {{ label(v.source) }} · {{ stops[v.stop as keyof typeof stops] }} ·
          并发 {{ v.concurrency }}
        </p>
        <p>
          {{ v.mode === "continuous" ? "持续生产" : goal + " " + v.target }}
        </p>
        <p v-if="!demo">
          {{ v.area }} · {{ v.lang }} · {{ label(v.kind) }} · 最少
          {{ v.minimum.toLocaleString() }} tokens
        </p>
        <p class="hint" v-if="v.max_calls || v.max_packs || v.minutes">
          调用 {{ v.max_calls || "不限" }} · 材料包
          {{ v.max_packs || "不限" }} · 分钟 {{ v.minutes || "不限" }}
        </p>
        <p :class="demo || v.budget ? 'hint' : 'warning'">
          {{
            demo
              ? "离线回放，不产生 API 费用"
              : v.budget
                ? "预算 ¥" + v.budget
                : "未设置费用上限，将按实际模型用量计费。"
          }}
        </p>
        <div class="row">
          <button @click="confirm?.close()">返回编辑</button
          ><button @click="launch" :disabled="busy" class="primary">
            <Play />启动批次
          </button>
        </div>
      </div>
    </dialog>
  </section>
</template>
