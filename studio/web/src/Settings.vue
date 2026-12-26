<script setup lang="ts">
import { ref, computed, onMounted } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import { Plus, Save, Trash2, PlugZap } from "lucide-vue-next";
import { uid, api, roles, label, flash, type Row } from "./store";
const s = ref<Row>(),
  tab = ref(0),
  saved = ref(""),
  busy = ref(false),
  catalog = ref<Row>({});
function install(data: Row) {
  for (const role of roles)
    data.bindings[role] ??= { model: "", backup: "", effort: "" };
  s.value = data;
  saved.value = JSON.stringify(data);
}
onMounted(async () => install(await api("settings")));
const dirty = computed(
  () => !!s.value && JSON.stringify(s.value) !== saved.value,
);
onBeforeRouteLeave(
  () => !dirty.value || confirm("离开将丢失未保存的配置，仍要离开？"),
);
async function save() {
  install(await api("settings", s.value, "PUT"));
  flash("设置已保存");
}
function addProvider() {
  s.value!.providers.push({
    id: uid(),
    name: "新服务商",
    url: "",
    protocol: "chat",
    limit: 4,
    enabled: true,
  });
}
function addModel(pid: string, name = "") {
  s.value!.models.unshift({
    id: uid(),
    name,
    provider: pid,
    window: 128000,
    reserve: 4096,
    encoding: "cl100k_base",
    tools: true,
  });
  tab.value = 1;
}
const provider = (id: string) => s.value?.providers.find((p) => p.id === id);
const available = computed(
  () => s.value?.models.filter((m) => provider(m.provider)?.enabled) || [],
);
async function check(role: string, pid = "") {
  busy.value = true;
  try {
    if (dirty.value) await save();
    if (pid) {
      catalog.value[pid] = await api("catalog/" + pid, {});
      flash("已获取 " + catalog.value[pid].length + " 个模型");
    } else flash((await api("test/" + role, {})).text);
  } finally {
    busy.value = false;
  }
}
function remove(list: Row[], obj: Row) {
  if (confirm("确认删除此配置？保存后生效。"))
    list.splice(list.indexOf(obj), 1);
}
function bindAll() {
  const b = s.value!.bindings;
  for (const r of roles) b[r].model = b.parse.model;
}
</script>
<template>
  <section class="stack" v-if="s">
    <div class="between">
      <div>
        <h1>设置</h1>
        <p class="sub">
          按顺序添加服务商、模型和角色绑定。测试会先保存配置，可能产生少量费用。
        </p>
      </div>
      <button class="primary" :disabled="!dirty || busy" @click="save">
        <Save />保存设置
      </button>
    </div>
    <div class="tabs">
      <button
        v-for="(n, i) in ['服务商', '模型目录', '角色绑定', '联网搜索']"
        @click="tab = i"
        :class="{ on: i === tab }"
      >
        {{ n }}
      </button>
    </div>
    <template v-if="tab === 0">
      <div class="between">
        <h2>模型服务商</h2>
        <button @click="addProvider"><Plus />添加服务商</button>
      </div>
      <div v-if="!s.providers.length" class="panel empty">
        <PlugZap />添加兼容 OpenAI 接口的模型服务商<small
          >密钥加密保存，保存后不再回显</small
        >
      </div>
      <article v-for="p in s.providers" :key="p.id" class="panel stack pad">
        <div class="between">
          <label class="check"
            ><input type="checkbox" v-model="p.enabled" />启用
            {{ p.name }}</label
          >
          <button
            class="icon"
            title="请先删除关联模型"
            :disabled="s.models.some((m) => m.provider === p.id)"
            @click="remove(s.providers, p)"
          >
            <Trash2 />
          </button>
        </div>
        <div class="grid2">
          <label>显示名称<input v-model.trim="p.name" /></label
          ><label
            >API 根地址<input v-model.trim="p.url" placeholder="https://…/v1"
          /></label>
          <label
            >API Key<input
              type="password"
              autocomplete="new-password"
              v-model.trim="p.key"
              :placeholder="
                p.configured ? '已设置，同地址留空保留' : '无鉴权可留空'
              " /></label
          ><label
            >协议<select v-model="p.protocol">
              <option value="chat">Chat Completions</option>
              <option value="responses">Responses</option>
            </select></label
          >
          <label
            >最大并发<input type="number" v-model="p.limit" min="1" max="64"
          /></label>
        </div>
        <div class="row">
          <button :disabled="busy || !p.enabled" @click="check('', p.id)">
            拉取模型</button
          ><select
            v-if="catalog[p.id]"
            class="fit"
            @change="addModel(p.id, ($event.target as HTMLSelectElement).value)"
          >
            <option disabled selected>选择模型加入目录</option>
            <option v-for="m in catalog[p.id]">{{ m }}</option></select
          ><button @click="addModel(p.id)">手动添加模型</button>
        </div>
      </article></template
    >
    <template v-else-if="tab === 1">
      <div class="between">
        <h2>模型与窗口</h2>
        <button
          :disabled="!s.providers.length"
          @click="addModel(s.providers[0].id)"
        >
          <Plus />添加模型
        </button>
      </div>
      <p class="hint">
        请按服务商实际参数填写。正文下限在批次中单独设置。价格单位为元 / 百万
        tokens，留空表示未定价。
      </p>
      <div v-if="!s.models.length" class="empty panel">
        请先配置服务商并添加模型
      </div>
      <article v-for="m in s.models" :key="m.id" class="panel stack pad">
        <div class="between">
          <h3>{{ m.name || "新模型" }}</h3>
          <button
            class="icon"
            title="请先解除角色绑定"
            :disabled="
              roles.some((r) =>
                [s?.bindings[r].model, s?.bindings[r].backup].includes(m.id),
              )
            "
            @click="remove(s.models, m)"
          >
            <Trash2 />
          </button>
        </div>
        <div class="grid2">
          <label
            >服务商<select v-model="m.provider">
              <option v-for="p in s.providers" :value="p.id">
                {{ p.name }}
              </option>
            </select></label
          ><label>模型 ID<input v-model.trim="m.name" /></label
          ><label>上下文窗口<input type="number" v-model="m.window" /></label
          ><label>输出预留<input type="number" v-model="m.reserve" /></label>
          <label v-for="(n, k) in { input: '输入价格', output: '输出价格' }"
            >{{ n
            }}<input
              type="number"
              min="0"
              step="any"
              :value="m[k]"
              @input="
                m[k] =
                  ($event.target as HTMLInputElement).value === ''
                    ? null
                    : Number(($event.target as HTMLInputElement).value)
              "
          /></label>
          <label
            >分词器<select v-model="m.encoding">
              <option>cl100k_base</option>
              <option>o200k_base</option>
            </select></label
          >
          <div class="row">
            <label
              class="check"
              v-for="(n, k) in {
                tools: '工具调用',
                reasoning: '推理',
                vision: '视觉',
              }"
              ><input type="checkbox" v-model="m[k]" />{{ n }}</label
            >
          </div>
        </div>
      </article></template
    >
    <template v-else-if="tab === 2"
      ><div class="between">
        <h2>生产角色</h2>
        <button :disabled="!s.bindings.parse.model" @click="bindAll">
          全部使用需求解析模型
        </button>
      </div>
      <p class="hint">
        搜索与出题需要工具调用。独立评测固定使用主模型，保持 8 次作答条件一致。
      </p>
      <article v-for="r in roles" class="panel pad stack">
        <div class="between">
          <h3>{{ label(r) }}</h3>
          <button :disabled="busy || !s.bindings[r].model" @click="check(r)">
            <PlugZap />测试
          </button>
        </div>
        <div class="bind">
          <label v-for="k in r === 'exam' ? ['model'] : ['model', 'backup']"
            >{{ k === "model" ? "主模型" : "备用模型"
            }}<select v-model="s.bindings[r][k]">
              <option value="">未配置</option>
              <option v-for="m in available" :value="m.id">
                {{ provider(m.provider).name }} / {{ m.name }}
              </option>
            </select></label
          >
          <label
            >推理强度<select v-model="s.bindings[r].effort">
              <option value="">服务商默认</option>
              <option v-for="n in ['low', 'medium', 'high']">{{ n }}</option>
            </select></label
          >
        </div>
      </article></template
    >
    <article v-else class="panel pad stack">
      <div class="between">
        <h2>搜索接口</h2>
        <button :disabled="busy" @click="check('web')">测试搜索</button>
      </div>
      <label
        >服务<select
          v-model="s.search_kind"
          @change="
            s.search_url =
              s.search_kind === 'brave'
                ? 'https://api.search.brave.com/res/v1/web/search'
                : ''
          "
        >
          <option value="brave">Brave Search</option>
          <option value="searxng">SearXNG</option>
        </select></label
      >
      <label
        >搜索地址<input
          v-model.trim="s.search_url"
          placeholder="https://…/search" /></label
      ><label v-if="s.search_kind === 'brave'"
        >API Key<input
          type="password"
          v-model.trim="s.search_key"
          :placeholder="s.search_configured ? '已设置，同地址留空保留' : ''"
      /></label>
    </article>
  </section>
</template>
