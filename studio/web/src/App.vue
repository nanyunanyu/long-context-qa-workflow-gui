<script setup lang="ts">
import { ref, onMounted } from "vue";
import {
  LayoutDashboard,
  Layers3,
  LibraryBig,
  PackageCheck,
  ChartNoAxesCombined,
  Settings2,
  LogOut,
  X,
  Radio,
} from "lucide-vue-next";
import { api, online, subscribe, sync, prefs, note, error } from "./store";
const nav = [
  ["/", "总览", LayoutDashboard],
  ["/batches", "生产批次", Layers3],
  ["/materials", "材料库", LibraryBig],
  ["/products", "成品库", PackageCheck],
  ["/usage", "用量", ChartNoAxesCombined],
  ["/settings", "设置", Settings2],
] as const;
const auth = ref(),
  pw = ref("");
async function init() {
  auth.value = await api("auth");
  if (auth.value.authenticated) {
    prefs.value = await api("prefs");
    subscribe();
  }
}
async function login() {
  await api("login", { password: pw.value });
  pw.value = "";
  await init();
}
async function logout() {
  await api("logout", {});
  location.reload();
}
onMounted(init);
</script>
<template>
  <div v-if="note" :class="['toast', { bad: error }]" role="status">
    {{ note }}<button @click="note = ''" aria-label="关闭"><X /></button>
  </div>
  <template v-if="auth?.authenticated">
    <header>
      <div class="wrap top">
        <router-link to="/" class="brand"
          ><span class="logo"><Layers3 /></span>长上下文 QA</router-link
        >
        <nav>
          <RouterLink
            v-for="[path, name, Icon] of nav"
            :key="path"
            :to="path"
            :class="{
              chosen: path === '/batches' && $route.path.startsWith('/batch/'),
            }"
            ><component :is="Icon" />{{ name }}</RouterLink
          >
        </nav>
        <div
          class="status"
          :class="{ off: !online }"
          :title="
            sync
              ? '上次同步 ' + new Date(sync).toLocaleTimeString()
              : '等待同步'
          "
        >
          <Radio />{{ online ? "服务在线" : sync ? "等待重连" : "连接中" }}
        </div>
        <button
          v-if="auth.password"
          class="icon"
          @click="logout"
          title="退出登录"
        >
          <LogOut />
        </button>
      </div>
    </header>
    <main class="wrap"><RouterView :key="$route.path" /></main>
  </template>
  <form v-else-if="auth" @submit.prevent="login" class="panel stack login">
    <h2>长上下文 QA</h2>
    <label
      >访问密码<input
        type="password"
        v-model="pw"
        required
        autocomplete="current-password" /></label
    ><button class="primary">进入控制台</button>
  </form>
</template>
