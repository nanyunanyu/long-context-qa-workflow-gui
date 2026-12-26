<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";
import {
  Plus,
  ArrowRight,
  PackageCheck,
  CircleCheckBig,
  Wallet,
  Layers3,
  Search,
  FileStack,
  SlidersHorizontal,
  ClipboardPenLine,
  ArrowUpRight,
  BookOpen,
  FlaskConical,
} from "lucide-vue-next";
import {
  active,
  api,
  batches,
  label,
  prefs,
  choose,
  percent,
  progress,
  target,
  time,
  money,
  tick,
  steps,
  type Row,
} from "./store";
import Draft from "./Draft.vue";
import Controls from "./Controls.vue";
const route = useRoute();
const edit = ref(false),
  wide = ref(false),
  q = ref(""),
  filter = ref(""),
  logs = ref<Row[]>([]),
  demo = ref(false);
const visible = computed(() =>
  batches.value.filter(
    (b) =>
      (!filter.value || b.status === filter.value) &&
      b.title.toLowerCase().includes(q.value.toLowerCase()),
  ),
);
const b = computed(
  () =>
    visible.value.find((x) => x.id === active.value?.id) || visible.value[0],
);
const stats = computed(() => {
  const batch = batches.value.filter((x) => x.cfg.source !== "demo");
  const sum = (k: string) => batch.reduce((n, v) => n + (v.counts[k] || 0), 0),
    done = sum("done"),
    judged =
      done +
      sum("rejected") +
      sum("borderline") +
      sum("disputed") +
      sum("revoked");
  return [
    ["合格入库", done + " 条", PackageCheck, "累计交付"],
    [
      "样本合格率",
      judged ? ((done / judged) * 100).toFixed(1) + "%" : "—",
      CircleCheckBig,
      judged + " 条已结束质检",
    ],
    [
      "预估费用",
      batch.some((x) => x.unpriced)
        ? "部分未定价"
        : money(batch.reduce((n, v) => n + v.spent, 0)),
      Wallet,
      batch.reduce((n, v) => n + v.calls, 0) + " 次调用",
    ],
    [
      "运行批次",
      batch.filter((x) => x.status === "running").length + " 批",
      Layers3,
      batch.filter((x) => x.status === "paused").length + " 批暂停",
    ],
  ] as const;
});
watch(
  [() => b.value?.id, tick],
  async ([id]) => {
    if (!id) return;
    const list = await api("log/" + id);
    if (b.value?.id === id) logs.value = list;
  },
  { immediate: true },
);
function open(test = false) {
  demo.value = test;
  edit.value = true;
}
function close() {
  edit.value = false;
  wide.value = false;
  filter.value = "";
  q.value = "";
}
function translate(v: string) {
  return v.replace(/[a-z_]+/g, (k) => label(k));
}
</script>
<template>
  <div class="between pagehead">
    <div>
      <h1>{{ route.path === "/" ? "生产总览" : "生产批次" }}</h1>
      <p class="sub">
        {{
          route.path === "/"
            ? "全部正式批次 · 不含离线回放"
            : "按批次管理进度、优先级与交付"
        }}
      </p>
    </div>
    <div class="row">
      <button v-if="batches.length && !edit" @click="open(true)">
        <FlaskConical />离线试跑</button
      ><button v-if="prefs.draft && !edit" @click="open()">
        <ClipboardPenLine />返回草稿</button
      ><button v-if="!edit" class="primary" @click="open()">
        <Plus />新建批次
      </button>
    </div>
  </div>
  <section v-if="route.path === '/' && !wide" class="metrics panel">
    <div v-for="[name, value, Icon, caption] in stats" :key="name">
      <div class="row text-xs muted"><component :is="Icon" />{{ name }}</div>
      <strong>{{ value }}</strong><small>{{ caption }}</small>
    </div>
  </section>
  <div
    class="split"
    :class="{ expanded: wide, editing: edit, fresh: !batches.length }"
  >
    <aside v-if="!wide" class="panel sidebar">
      <div class="between pad">
        <h2>
          批次列表 <small>{{ visible.length }}</small>
        </h2>
        <select class="fit" v-model="filter" aria-label="批次状态">
          <option value="">全部状态</option>
          <option
            v-for="s in [
              'running',
              'paused',
              'staged',
              'completed',
              'cancelled',
            ]"
            :value="s"
          >
            {{ label(s) }}
          </option>
        </select>
      </div>
      <div class="search">
        <Search /><input
          v-model="q"
          placeholder="搜索批次名称"
          aria-label="搜索批次"
        />
      </div>
      <button v-if="edit" class="batchrow current" @click="open(demo)">
        <b>编辑草稿</b><small>自动保存</small>
      </button>
      <div class="batchlist">
        <button
          v-for="x in visible"
          :key="x.id"
          class="batchrow"
          :class="{ current: !edit && x.id === b?.id }"
          @click="
            edit = false;
            choose(x.id);
          "
        >
          <span class="between"
            ><b>{{ x.title }}</b
            ><span :class="['pill', x.status]">{{
              label(x.status)
            }}</span></span
          >
          <span class="between"
            ><small>{{ label(x.cfg.source) }} · {{ time(x.created) }}</small
            ><span class="num">{{ progress(x) }} / {{ target(x) }}</span></span
          ><span class="track"
            ><i :style="{ width: percent(x) + '%' }"></i
          ></span>
        </button>
        <div v-if="!visible.length" class="empty">
          <FileStack />{{ batches.length ? "没有匹配的批次" : "还没有生产批次"
          }}<small v-if="!batches.length"
            >从一个生产目标或一组本地材料开始</small
          >
        </div>
      </div>
    </aside>
    <Draft
      v-if="edit"
      :key="String(demo)"
      v-model:wide="wide"
      :demo="demo"
      @close="close"
    />
    <section v-else-if="b" class="panel pad stack">
      <div class="between">
        <span class="eyebrow">{{ b.cfg.area }} · {{ label(b.cfg.source) }}</span
        ><span :class="['pill', b.status]">{{ label(b.status) }}</span>
      </div>
      <h2 class="title">{{ b.title }}</h2>
      <div class="between">
        <span
          >{{ label(b.cfg.mode) }} · {{ b.cfg.minimum.toLocaleString() }}+
          tokens</span
        ><b
          >{{ progress(b) }} / {{ target(b) }}
          <small v-if="b.cfg.mode !== 'continuous' && b.status === 'paused'">
            · 缺口 {{ Math.max(0, b.cfg.target - progress(b)) }}</small
          ></b
        >
      </div>
      <div class="track"><i :style="{ width: percent(b) + '%' }"></i></div>
      <div class="between">
        <small>已入库 {{ b.counts.done || 0 }} 条 · {{ b.calls }} 次调用</small
        ><small>预估 {{ b.unpriced ? "未定价" : money(b.spent) }}</small>
      </div>
      <div v-if="b.reason" :class="b.status === 'paused' ? 'warning' : 'hint'">
        {{ b.reason }}
      </div>
      <router-link
        v-if="b.counts.disputed"
        class="warning between"
        :to="'/batch/' + b.id + '?state=disputed'"
        >{{ b.counts.disputed }} 条争议样本已隔离 <ArrowUpRight
      /></router-link>
      <div v-if="b.status === 'running'" class="flow">
        <div v-for="s in steps">
          <small>{{ label(s) }}</small><b>{{ b.counts[s] || 0 }}</b>
        </div>
      </div>
      <Controls :b="b" :key="b.id" />
      <div class="between divider">
        <h3>最近动态</h3>
        <router-link class="link" :to="'/batch/' + b.id"
          >批次详情 <ArrowRight
        /></router-link>
      </div>
      <div>
        <div v-for="e in logs.slice(0, 5)" class="event">
          <small>{{ time(e.created) }}</small><span>{{
            translate(e.note)
          }}</span>
        </div>
      </div>
    </section>
    <section v-else-if="batches.length" class="panel empty">
      <Search />没有匹配的批次<button @click="close">重置筛选</button>
    </section>
    <section v-else class="panel welcome">
      <div class="hero-icon"><Layers3 /></div>
      <h2>开始第一批长上下文 QA</h2>
      <p>
        指定研究领域和交付目标，系统将自动选材、出题、评测并归档。也可以先用内置材料体验完整流程。
      </p>
      <div class="row">
        <button class="primary" @click="open(true)">
          <FlaskConical />离线试跑</button
        ><RouterLink class="btn" to="/settings"
          ><SlidersHorizontal />配置模型</RouterLink
        >
      </div>
      <RouterLink class="link" to="/materials"
        ><BookOpen />导入本地材料</RouterLink
      >
    </section>
  </div>
</template>
