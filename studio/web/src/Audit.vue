<script setup lang="ts">
import { ref, computed, onMounted, nextTick } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ArrowLeft, ChevronLeft, ChevronRight, Search } from "lucide-vue-next";
import { api, label, refresh, flash, type Row } from "./store";
const route = useRoute(),
  router = useRouter(),
  i = ref<Row>(),
  id = String(route.params.id);
const order: string[] = JSON.parse(sessionStorage.order || "[]"),
  pos = order.indexOf(id);
const tab = ref(0),
  round = ref(0),
  query = ref(""),
  index = ref(0),
  mark = ref<HTMLElement>(),
  reader = ref<HTMLElement>();
const d = computed(() => i.value?.payload || {}),
  gold = computed(() => d.value.gold);
const body = computed(() => i.value?.context || "");
const hit = computed(() =>
  query.value ? body.value.indexOf(query.value, index.value) : -1,
);
async function jump(s: string, offset = 0) {
  tab.value = 0;
  query.value = s;
  index.value = offset;
  await nextTick();
  if (hit.value < 0 && offset) return jump(s);
  if (mark.value && reader.value)
    reader.value.scrollTop =
      mark.value.offsetTop - reader.value.clientHeight / 3;
  else if (query.value) flash("正文中没有匹配内容", true);
  if (mark.value && window.innerWidth <= 800)
    mark.value.scrollIntoView({ block: "center" });
}
onMounted(async () => {
  i.value = await api("items/" + id);
  if (i.value?.stage === "disputed") tab.value = 2;
  else if (gold.value) jump(gold.value.evidence[0]);
});
function back() {
  if (window.history.state?.back) router.back();
  else router.push(sessionStorage.back || "/");
}
async function revoke() {
  if (confirm("打回后此样本将从后续交付中移除，确认继续？")) {
    await api("items/" + id + "/revoke", {});
    await refresh();
    back();
  }
}
</script>
<template>
  <div class="stack" v-if="i">
    <div class="between">
      <button class="flat" @click="back"><ArrowLeft />返回列表</button>
      <div class="row">
        <small v-if="pos >= 0">{{ pos + 1 }} / {{ order.length }}</small
        ><button
          :disabled="pos <= 0"
          @click="router.replace('/sample/' + order[pos - 1])"
        >
          <ChevronLeft />上一条</button
        ><button
          :disabled="pos < 0 || pos >= order.length - 1"
          @click="router.replace('/sample/' + order[pos + 1])"
        >
          下一条<ChevronRight />
        </button>
      </div>
    </div>
    <div class="reading">
      <article class="panel pad stack">
        <div class="between">
          <small>样本 #{{ i.seq }}</small
          ><span :class="['pill', i.stage]">{{ label(i.stage) }}</span>
        </div>
        <template v-if="gold">
          <h2 class="!leading-relaxed">{{ gold.question }}</h2>
          <div v-for="(o, n) in gold.options">
            {{ String.fromCharCode(65 + Number(n)) }}. {{ o }}
          </div>
          <div>
            <small>标准答案</small>
            <p class="answer">{{ gold.answer }}</p>
          </div>
          <p>{{ gold.reason }}</p>
          <div class="row">
            <button
              class="soft"
              v-for="(e, n) in gold.evidence"
              @click="jump(e)"
            >
              E{{ Number(n) + 1 }} · 定位原文
            </button>
          </div>
        </template>
        <div v-if="i.reason || d.verdict?.why || d.review?.why" class="warning">
          {{ i.reason || d.verdict?.why || d.review?.why }}
        </div>
        <div v-if="d.audit" class="hint">
          材料评分 {{ d.audit.score }} · {{ d.audit.tokens }} tokens
          <p>{{ d.audit.reason }}</p>
        </div>
        <details v-if="i.sources?.length">
          <summary>
            原始材料 <small>{{ i.sources.length }} 份</small>
          </summary>
          <div v-for="s in i.sources">
            <a
              :href="'/api/materials/' + s.id + '?raw=true'"
              class="link"
              download
              >{{ s.name }} · 下载</a
            >
            <p v-if="s.url">{{ s.url }}</p>
            <small>{{ s.license || "未声明许可" }}</small>
          </div>
        </details>
        <button
          class="danger self-start"
          v-if="i.stage === 'done'"
          @click="revoke"
        >
          打回样本
        </button>
      </article>
      <article class="panel pad stack">
        <div class="tabs">
          <button
            v-for="(t, n) in ['原文证据', '8 次作答', '消融复核']"
            :class="{ on: tab === n }"
            @click="tab = n"
          >
            {{ t }}
          </button>
        </div>
        <section v-show="tab === 0" class="stack">
          <form class="row" @submit.prevent="jump(query, hit + 1)">
            <input
              placeholder="搜索原文"
              v-model="query"
              @input="index = 0"
              class="flex-1"
            /><button><Search />下一处</button>
          </form>
          <div class="reader" ref="reader">
            <template v-if="hit >= 0"
              >{{ body.slice(0, hit) }}<mark ref="mark">{{ query }}</mark
              >{{ body.slice(hit + query.length) }}</template
            ><template v-else>{{ body || "材料尚未就绪" }}</template>
          </div>
        </section>
        <template v-if="tab === 1 && d.runs">
          <h3>
            答对 {{ d.correct }} / 8 次 <small>{{ d.evaluation?.model }}</small>
          </h3>
          <div class="rounds">
            <button
              v-for="(r, n) in d.runs"
              :class="{ soft: round === n }"
              @click="round = Number(n)"
            >
              {{ Number(n) + 1 }} ·
              {{ r.rechecked ? "改判" : r.correct ? "正确" : "错误" }}
            </button>
          </div>
          <p class="long">{{ d.runs[round].answer }}</p>
          <p class="hint">{{ d.runs[round].why }}</p>
        </template>
        <template v-else-if="tab === 2 && d.ablation">
          <details
            v-for="(n, k) in {
              none: '无上下文',
              truncated: '截断上下文',
              full: '完整上下文',
            }"
          >
            <summary>
              {{ n }} · {{ d.ablation[k].correct ? "答对" : "答错" }}
            </summary>
            <p>{{ d.ablation[k].answer }}</p>
            <small>{{ d.ablation[k].why }}</small>
            <p v-for="(x, j) in d.extra?.[k]">
              追加 {{ Number(j) + 1 }} · {{ x.correct ? "答对" : "答错" }} ·
              {{ x.answer }}
            </p>
          </details>
          <p v-if="d.review">零分复验 · {{ d.review.why }}</p>
          <p class="hint">{{ d.verdict?.why || "三组对照已完成" }}</p>
        </template>
        <div v-else-if="tab === 2 && d.review" class="hint">
          零分复验 · {{ d.review.why }}
        </div>
        <div v-else-if="tab !== 0" class="empty">此阶段暂无结果</div>
      </article>
    </div>
  </div>
</template>
