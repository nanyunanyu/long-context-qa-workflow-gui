<script setup lang="ts">
import { ref, computed } from "vue";
import { Pause, Play, Square } from "lucide-vue-next";
import { api, refresh, flash, clone, stops, type Row } from "./store";
const props = defineProps<{ b: Row }>();
const modal = ref<HTMLDialogElement>(),
  args = ref<Row>({}),
  busy = ref(false),
  docs = ref<Row[]>([]);
const endOptions = computed(() =>
  Object.keys(stops).slice(Object.keys(stops).indexOf(props.b.cfg.stop) + 1),
);
async function resume() {
  args.value = { ...clone(props.b.cfg), stop: "done", refill: false };
  if (props.b.cfg.source === "local") docs.value = await api("materials");
  modal.value?.showModal();
}
async function act(action: string, data = {}) {
  if (
    action === "cancel" &&
    !confirm("停止后本批不能续跑，已入库样本仍会保留。确认停止？")
  )
    return;
  busy.value = true;
  try {
    await api("batches/" + props.b.id + "/" + action, data);
    modal.value?.close();
    await refresh();
    flash("批次已更新");
  } catch (e) {
    modal.value?.close();
    throw e;
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <div v-if="['running', 'paused', 'staged'].includes(b.status)" class="row">
    <button
      v-if="b.status === 'running'"
      :disabled="busy"
      @click="act('pause')"
    >
      <Pause />暂停
    </button>
    <button v-else class="primary" @click="resume"><Play />继续生产</button>
    <button @click="act('cancel')" :disabled="busy"><Square />停止</button>
    <select
      class="fit"
      aria-label="优先级"
      :value="b.priority"
      @change="
        act('priority', { value: ($event.target as HTMLSelectElement).value })
      "
    >
      <option value="1">低优先级</option>
      <option value="2">普通优先级</option>
      <option value="3">高优先级</option>
    </select>
  </div>
  <dialog ref="modal">
    <form @submit.prevent="act('resume', args)" class="stack">
      <h2>继续生产</h2>
      <p>{{ b.title }}</p>
      <template v-if="b.status === 'staged'">
        <label
          >运行至<select v-model="args.stop">
            <option v-for="key in endOptions" :value="key">
              {{ stops[key as keyof typeof stops] }}
            </option>
          </select></label
        >
        <label class="check"
          ><input type="checkbox" v-model="args.refill" />自动补产</label
        ><label v-if="args.refill"
          >最终目标<input type="number" min="1" required v-model="args.target"
        /></label>
        <p v-else class="hint">只处理已有任务，不额外补充材料。</p></template
      >
      <template v-if="b.cfg.source === 'local'"
        ><label v-for="doc in docs.filter((x) => !x.meta.demo)" class="check"
          ><input type="checkbox" :value="doc.id" v-model="args.docs" />{{
            doc.name
          }}</label
        ></template
      >
      <template v-if="b.cfg.source === 'web'"
        ><label>允许的网站<input v-model="args.allow" /></label
        ><label>优先的网站<input v-model="args.prefer" /></label
      ></template>
      <div class="grid2">
        <label
          v-for="(n, k) in {
            budget: '预算（元）',
            minutes: '时长（分钟）',
            max_calls: '模型调用次数',
            max_packs: '材料包数',
          }"
          >{{ n
          }}<input
            type="number"
            step="any"
            placeholder="不限"
            :value="args[k]"
            @input="
              args[k] =
                Number(($event.target as HTMLInputElement).value) || null
            "
        /></label>
      </div>
      <div class="row">
        <button type="button" @click="modal?.close()">取消</button
        ><button class="primary" :disabled="busy">确认续跑</button>
      </div>
    </form>
  </dialog>
</template>
