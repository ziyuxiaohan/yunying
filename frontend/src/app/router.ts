import { createRouter, createWebHistory } from "vue-router";
import AppShell from "./AppShell.vue";
import { useAuth } from "./auth";
export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/login", component: () => import("../pages/LoginPage.vue") },
    {
      path: "/",
      component: AppShell,
      children: [
        { path: "", redirect: "/purchase-in" },
        {
          path: "dashboard",
          component: () => import("../pages/DashboardPage.vue"),
        },
        {
          path: "purchase-in",
          component: () => import("../pages/PurchasePage.vue"),
        },
        { path: "ledger", component: () => import("../pages/LedgerPage.vue") },
        {
          path: "balances",
          component: () => import("../pages/BalancePage.vue"),
        },
        {
          path: "master/:resource",
          component: () => import("../pages/MasterDataPage.vue"),
        },
        {
          path: "system/:resource",
          component: () => import("../pages/SystemPage.vue"),
        },
        {
          path: "settings",
          component: () => import("../pages/SettingsPage.vue"),
        },
      ],
    },
    { path: "/:pathMatch(.*)*", redirect: "/purchase-in" },
  ],
});
router.beforeEach(async (to) => {
  const auth = useAuth();
  if (to.path === "/login") return true;
  if (!auth.user) {
    try {
      await auth.restore();
    } catch {
      return { path: "/login", query: { redirect: to.fullPath } };
    }
  }
  if (
    !auth.manager &&
    ["/system/users", "/system/audit-events", "/system/exports"].includes(
      to.path,
    )
  )
    return "/purchase-in";
  return true;
});
window.addEventListener("linlin-unauthorized", () => {
  useAuth().clear();
  if (router.currentRoute.value.path !== "/login")
    router.replace({
      path: "/login",
      query: { redirect: router.currentRoute.value.fullPath },
    });
});
