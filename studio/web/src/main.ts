import { createApp } from "vue";
import { createRouter, createWebHashHistory } from "vue-router";
import App from "./App.vue";
import Home from "./Home.vue";
import Batch from "./Batch.vue";
import Library from "./Library.vue";
import Audit from "./Audit.vue";
import Settings from "./Settings.vue";
import { flash } from "./store";
import "./theme.css";
const router = createRouter({
  history: createWebHashHistory(),
  scrollBehavior: (_a, _b, saved) => saved || { top: 0 },
  routes: [
    { path: "/", component: Home },
    { path: "/batches", component: Home },
    { path: "/batch/:id", component: Batch },
    { path: "/sample/:id", component: Audit },
    ...["materials", "products", "usage"].map((x) => ({
      path: "/" + x,
      component: Library,
    })),
    { path: "/settings", component: Settings },
    { path: "/:pathMatch(.*)*", redirect: "/" },
  ],
});
const app = createApp(App);
app.config.errorHandler = (e: any) => flash(e.message || "操作未完成", true);
window.addEventListener("unhandledrejection", (e) =>
  flash(e.reason?.message || "连接失败", true),
);
app.use(router).mount("#app");
