<script setup lang="ts">
import { ref, computed, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Upload, Download, X, FileText } from "lucide-vue-next";
import {
  api,
  flash,
  batches,
  time,
  tick,
  label,
  money,
  type Row,
} from "./store";
const route = useRoute(),
  router = useRouter(),
  materials = route.path === "/materials",
  usage = route.path === "/usage";
const docs = ref<Row[]>([]),
  detail = ref<Row>(),
  modal = ref<HTMLDialogElement>(),
  license = ref(""),
  busy = ref(false);
const selected = ref<string[]>([]),
  q = ref(String(route.query.q || "")),
  batch = ref(String(route.query.batch || "")),
  demo = ref(route.query.demo === "1");
const visible = computed(() =>
  docs.value.filter(
    (x) =>
      (usage ||
        (materials ? !!x.meta.demo : x.source === "demo") === demo.value) &&
      (!batch.value || x.batch === batch.value) &&
      [x.title, x.name, x.model, x.question, x.url, x.error, label(x.role)]
        .join(" ")
        .toLowerCase()
        .includes(q.value.toLowerCase()),
  ),
);
async function reload() {
  const k = batch.value;
  const data = await api(
    materials
      ? "materials"
      : usage
        ? "calls?batch=" + encodeURIComponent(k)
        : "items",
  );
  if (k === batch.value) docs.value = data;
}
watch(tick, reload, { immediate: true });
watch([q, batch, demo], () => {
  selected.value = [];
  router.replace({
    query: { q: q.value, batch: batch.value, demo: demo.value ? "1" : "0" },
  });
  if (usage) reload();
});
async function upload(e: Event) {
  const input = e.target as HTMLInputElement;
  busy.value = true;
  try {
    for (const file of Array.from(input.files || [])) {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("license", license.value);
      await api("materials", fd);
    }
    flash("导入完成，重复正文已去重");
    demo.value = false;
    q.value = "";
  } finally {
    busy.value = false;
    input.value = "";
    await reload();
  }
}
async function inspect(i: Row) {
  if (materials) {
    detail.value = await api("materials/" + i.id);
    modal.value?.showModal();
    return;
  }
  sessionStorage.order = JSON.stringify(visible.value.map((x) => x.id));
  sessionStorage.back = route.fullPath;
  router.push("/sample/" + i.id);
}
async function download(fmt: string) {
  busy.value = true;
  try {
    const res = await fetch("/api/export/" + fmt, {
      method: "POST",
      headers: { "X-LCQA": "web", "Content-Type": "application/json" },
      body: JSON.stringify(selected.value),
    });
    if (!res.ok) throw Error((await res.json()).detail || "导出失败");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await res.blob());
    link.download = "lcqa-" + selected.value.length + "." + fmt;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  } finally {
    busy.value = false;
  }
}
const total = computed(() =>
  visible.value.reduce((a, x) => a + (x.cost || 0), 0),
);
</script>
<template>
  <section class="stack">
    <div class="between">
      <div>
        <h1>{{ materials ? "材料库" : usage ? "用量明细" : "成品库" }}</h1>
        <p class="sub">
          {{
            materials
              ? "原文件与清洗后的长文，可用于本地生产"
              : usage
                ? "最近 500 次模型调用 · 估算费用不含外部搜索"
                : "仅展示通过质检的样本，勾选后可合并交付"
          }}
        </p>
      </div>
      <div class="row" v-if="!usage">
        <button
          :class="{ soft: demo }"
          @click="
            demo = !demo;
            batch = '';
          "
        >
          {{ demo ? "返回正式库" : "查看离线回放" }}
        </button>
        <button
          v-if="selected.length"
          v-for="f in ['jsonl', 'zip']"
          class="primary"
          :disabled="busy"
          @click="download(f)"
        >
          <Download />{{ f.toUpperCase() }} · {{ selected.length }}
        </button>
      </div>
    </div>
    <div v-if="materials && !demo" class="panel pad row">
      <input
        class="flex-1"
        v-model="license"
        placeholder="使用许可或授权说明，适用于本次导入"
      /><label class="btn primary"
        ><Upload />{{ busy ? "正在导入" : "导入材料"
        }}<input
          type="file"
          :disabled="busy"
          class="sr-only"
          accept=".md,.txt,.html,.htm,.pdf"
          multiple
          @change="upload" /></label
      ><small>PDF / HTML / MD / TXT</small>
    </div>
    <div class="between">
      <h3>
        共 {{ visible.length }} 条
        <small v-if="usage"> · 已计价 {{ money(total) }}</small>
      </h3>
      <div class="row">
        <select class="fit" v-if="!materials" v-model="batch">
          <option value="">全部批次</option>
          <option
            v-for="b in batches.filter(
              (x) => usage || (x.cfg.source === 'demo') === demo,
            )"
            :value="b.id"
          >
            {{ b.title }}
          </option></select
        ><input
          class="fit"
          v-model="q"
          :placeholder="
            materials
              ? '搜索材料或网址'
              : usage
                ? '搜索模型或异常'
                : '搜索题目或批次'
          "
        />
      </div>
    </div>
    <div class="panel tablewrap">
      <table v-if="materials">
        <thead>
          <tr>
            <th>名称</th>
            <th>来源</th>
            <th>Tokens</th>
            <th>导入时间</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="x in visible"
            :key="x.id"
            class="click"
            @click="inspect(x)"
          >
            <td>
              <button class="flat left"><FileText />{{ x.name }}</button>
            </td>
            <td>{{ x.url || "本地" }}</td>
            <td>{{ x.tokens.toLocaleString() }}</td>
            <td>{{ time(x.created) }}</td>
          </tr>
        </tbody>
      </table>
      <table v-else-if="usage">
        <thead>
          <tr>
            <th>时间</th>
            <th>角色</th>
            <th>模型</th>
            <th>输入 / 输出</th>
            <th>估算</th>
            <th>状态</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in visible" :key="x.id">
            <td>{{ time(x.created) }}</td>
            <td>
              {{ label(x.role) }}<br /><RouterLink
                v-if="x.batch"
                class="link"
                :to="'/batch/' + x.batch"
                >{{ batches.find((b) => b.id === x.batch)?.title }}</RouterLink
              >
            </td>
            <td>
              {{ x.model }} <small v-if="x.backup">备用</small
              ><small v-if="x.attempt > 1"> · 第 {{ x.attempt }} 次尝试</small>
            </td>
            <td>{{ x.input }} / {{ x.output }}</td>
            <td>{{ money(x.cost) }}</td>
            <td>
              <span :class="['pill', x.status]">{{ label(x.status) }}</span>
              {{ x.error }}
            </td>
          </tr>
        </tbody>
      </table>
      <table v-else>
        <thead>
          <tr>
            <th>
              <input
                type="checkbox"
                aria-label="全选"
                :checked="
                  !!visible.length && selected.length === visible.length
                "
                @change="
                  selected =
                    selected.length === visible.length
                      ? []
                      : visible.map((v) => v.id)
                "
              />
            </th>
            <th>题目</th>
            <th>批次</th>
            <th>材料评分</th>
            <th>答对次数</th>
            <th>入库时间</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="x in visible"
            :key="x.id"
            class="click"
            @click="inspect(x)"
          >
            <td @click.stop>
              <input
                type="checkbox"
                :aria-label="x.question"
                v-model="selected"
                :value="x.id"
              />
            </td>
            <td>
              <button class="flat left">{{ x.question }}</button>
            </td>
            <td>{{ x.title }}</td>
            <td>{{ x.score }}</td>
            <td>{{ x.correct }} / 8</td>
            <td>{{ time(x.updated) }}</td>
          </tr>
        </tbody>
      </table>
      <div v-if="!visible.length" class="empty"><FileText />暂无匹配记录</div>
    </div>
  </section>
  <dialog ref="modal" class="large">
    <section v-if="detail" class="stack">
      <div class="between">
        <h2>{{ detail.name }}</h2>
        <button aria-label="关闭" @click="modal?.close()"><X /></button>
      </div>
      <p>{{ detail.url || "本地导入" }} · {{ detail.tokens }} tokens</p>
      <p class="hint">{{ detail.meta.license || "未声明许可" }}</p>
      <p v-if="detail.meta.audit" class="hint">
        最近审核 · {{ detail.meta.audit.score }} 分 ·
        {{ detail.meta.audit.reason }}
      </p>
      <div class="row">
        <RouterLink
          class="link"
          v-for="b in detail.batches"
          :to="'/batch/' + b.id"
          >{{ b.title }}</RouterLink
        >
      </div>
      <div class="reader">{{ detail.body }}</div>
      <a
        class="link"
        :href="'/api/materials/' + detail.id + '?raw=true'"
        download
        ><Download />下载原文件</a
      >
    </section>
  </dialog>
</template>
