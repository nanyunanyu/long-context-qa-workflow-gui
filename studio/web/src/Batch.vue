<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ArrowLeft, ArrowRight, Download } from "lucide-vue-next";
import Controls from "./Controls.vue";
import {
  api,
  batches,
  label,
  progress,
  target,
  percent,
  time,
  tick,
  money,
  type Row,
} from "./store";
const route = useRoute(),
  router = useRouter(),
  id = String(route.params.id);
const b = computed(() => batches.value.find((x) => x.id === id));
const rows = ref<Row[]>([]),
  q = ref(String(route.query.q || "")),
  state = ref(String(route.query.state || ""));
const visible = computed(() =>
  rows.value.filter(
    (i) =>
      (!state.value || state.value === i.stage) &&
      (i.question || "#" + i.seq).toLowerCase().includes(q.value.toLowerCase()),
  ),
);
watch(tick, async () => (rows.value = await api("items?batch=" + id)), {
  immediate: true,
});
function inspect(i: Row) {
  sessionStorage.order = JSON.stringify(visible.value.map((x) => x.id));
  sessionStorage.back = route.fullPath;
  router.push("/sample/" + i.id);
}
watch([state, q], () =>
  router.replace({ query: { state: state.value, q: q.value } }),
);
</script>
<template>
  <section v-if="b" class="stack">
    <RouterLink to="/" class="link"><ArrowLeft />返回总览</RouterLink>
    <div class="between">
      <div class="row">
        <h1>{{ b.title }}</h1>
        <span :class="['pill', b.status]">{{ label(b.status) }}</span>
      </div>
      <Controls :b="b" />
    </div>
    <div class="panel pad stack">
      <div class="between">
        <span
          >{{ b.cfg.area }} · {{ label(b.cfg.source) }} ·
          {{ label(b.cfg.mode) }}</span
        ><b>{{ progress(b) }} / {{ target(b) }}</b>
      </div>
      <div class="track"><i :style="{ width: percent(b) + '%' }"></i></div>
      <small>{{ b.reason || "正在后台处理" }}</small>
      <div class="limits">
        <div>
          <small>预估费用</small
          ><b
            >{{ b.unpriced ? "部分未定价" : money(b.spent) }} /
            {{ b.cfg.budget ? money(b.cfg.budget) : "不限" }}</b
          >
        </div>
        <div>
          <small>模型调用</small
          ><b>{{ b.calls }} / {{ b.cfg.max_calls || "不限" }}</b>
        </div>
        <div>
          <small>处理材料包</small
          ><b
            >{{ b.next_round - (b.counts.empty || 0) }} /
            {{ b.cfg.max_packs || "不限" }}</b
          >
        </div>
        <div>
          <small>运行分钟</small
          ><b
            >{{ (b.seconds / 60).toFixed(1) }} /
            {{ b.cfg.minutes || "不限" }}</b
          >
        </div>
      </div>
      <div class="row">
        <a
          v-for="f in ['jsonl', 'zip']"
          v-if="b.counts.done"
          :href="'/api/export/' + f + '?batch=' + id"
          class="btn"
          download
          ><Download />{{ f.toUpperCase() }}</a
        >
        <RouterLink class="link" :to="'/usage?batch=' + id"
          >查看调用明细</RouterLink
        >
      </div>
    </div>
    <button
      v-if="b.counts.disputed"
      class="warning between"
      @click="
        state = 'disputed';
        q = '';
      "
    >
      {{ b.counts.disputed }} 条争议样本已隔离，未计入交付
      <span>筛选争议 <ArrowRight class="inline" /></span>
    </button>
    <div class="between">
      <h2>
        样本明细 <small>{{ visible.length }}</small>
      </h2>
      <div class="row">
        <input class="fit" v-model="q" placeholder="搜索题目" /><select
          class="fit"
          v-model="state"
        >
          <option value="">全部状态</option>
          <option v-for="(_, s) in b.counts" :value="s">
            {{ label(String(s)) }}
          </option>
        </select>
      </div>
    </div>
    <div class="panel tablewrap">
      <table>
        <thead>
          <tr>
            <th>编号</th>
            <th>题目 / 执行信息</th>
            <th>材料评分</th>
            <th>答对次数</th>
            <th>状态</th>
            <th>更新</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="i in visible"
            :key="i.id"
            @click="inspect(i)"
            class="click"
          >
            <td>#{{ i.seq }}</td>
            <td>
              <button class="flat left">
                {{ i.question || i.reason || label(i.stage) }}
              </button>
            </td>
            <td>{{ i.score ?? "—" }}</td>
            <td>{{ i.correct == null ? "—" : i.correct + " / 8" }}</td>
            <td>
              <span :class="['pill', i.stage]">{{ label(i.stage) }}</span>
            </td>
            <td>{{ time(i.updated) }}</td>
          </tr>
        </tbody>
      </table>
      <div v-if="!visible.length" class="empty">暂无匹配样本</div>
    </div>
  </section>
</template>
