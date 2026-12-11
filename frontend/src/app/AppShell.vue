<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useAuth } from "./auth";
import { messageOf } from "./api";
import { ElMessage } from "element-plus";
import {
  LayoutDashboard,
  ClipboardList,
  WalletCards,
  Database,
  LogOut,
  Menu,
  ChevronDown,
  Wallet,
  Bell,
  History,
  Users,
  RefreshCw,
  Settings,
  Download,
  Upload,
} from "lucide-vue-next";
const route = useRoute(),
  router = useRouter(),
  auth = useAuth(),
  collapsed = ref(false);
const mastersExpanded = ref(route.path.startsWith("/master/"));
const systemExpanded = ref(
  route.path.startsWith("/system/") || route.path === "/settings",
);
const shortNames: Record<string, string> = {
  suppliers: "供应",
  prices: "价格",
  accounts: "账户",
  subjects: "科目",
  "subject-details": "明细",
  shops: "店铺",
  operators: "运营",
  "shop-operators": "关联",
  "business-types": "分类",
};
const masters = [
  ["suppliers", "供应商"],
  ["prices", "供应商价格"],
  ["accounts", "资金账户"],
  ["subjects", "会计科目"],
  ["subject-details", "二级明细"],
  ["shops", "店铺"],
  ["operators", "运营人员"],
  ["shop-operators", "店铺与运营关联"],
  ["business-types", "业务分类"],
];
const primaryNav = computed(() => [
  { to: "/dashboard", label: "工作台", icon: LayoutDashboard },
  { to: "/purchase-in", label: "采购入库", icon: ClipboardList },
  { to: "/ledger", label: "记账管理", icon: WalletCards },
  { to: "/balances", label: "账户余额", icon: Wallet },
]);
const systemNav = computed(() => [
  { to: "/system/sync-runs", label: "同步任务", icon: RefreshCw },
  { to: "/system/notifications", label: "系统通知", icon: Bell },
  ...(auth.manager
    ? [
        { to: "/system/users", label: "账号管理", icon: Users },
        { to: "/system/audit-events", label: "操作日志", icon: History },
        { to: "/system/exports", label: "导出任务", icon: Download },
      ]
    : []),
  { to: "/system/imports", label: "导入任务", icon: Upload },
  { to: "/settings", label: "系统设置", icon: Settings },
]);
watch(
  () => route.path,
  (path) => {
    if (path.startsWith("/master/")) mastersExpanded.value = true;
    if (path.startsWith("/system/") || path === "/settings")
      systemExpanded.value = true;
  },
);
const title = computed(
  () =>
    masters.find((m) => route.path === "/master/" + m[0])?.[1] ||
    [...primaryNav.value, ...systemNav.value].find((n) => n.to === route.path)
      ?.label ||
    "运营分析系统",
);
const role = computed(
  () =>
    ({
      supervisor: "公司主管",
      finance_manager: "财务负责人",
      finance: "财务人员",
    })[auth.user?.role || "finance"],
);
async function logout() {
  try {
    await auth.logout();
    await router.replace("/login");
  } catch (e) {
    ElMessage.error(messageOf(e));
  }
}
</script>
<template>
  <div class="shell">
    <a class="skip-link" href="#workspace">跳到主要内容</a>
    <aside class="sidebar" :class="{ collapsed }">
      <router-link class="brand" to="/dashboard"
        ><span class="brand-mark">L</span
        ><span class="nav-label">运营分析系统</span></router-link
      >
      <nav class="nav-list" aria-label="业务导航">
        <router-link
          v-for="item in primaryNav"
          :key="item.to"
          :to="item.to"
          class="nav-item"
          :title="item.label"
          ><component :is="item.icon" :size="18" /><span class="nav-label">{{
            item.label
          }}</span></router-link
        >
        <section class="nav-section">
          <button
            id="masters-menu-toggle"
            class="nav-group"
            :class="{ 'has-active-child': route.path.startsWith('/master/') }"
            type="button"
            :aria-expanded="mastersExpanded"
            aria-controls="masters-submenu"
            title="基础资料"
            @click="mastersExpanded = !mastersExpanded"
          >
            <Database :size="16" /><span class="nav-label">基础资料</span>
            <ChevronDown
              class="nav-group-chevron"
              :class="{ 'is-closed': !mastersExpanded }"
              :size="16"
              aria-hidden="true"
            />
          </button>
          <div id="masters-submenu" v-show="mastersExpanded">
            <router-link
              v-for="m in masters"
              :key="m[0]"
              :to="'/master/' + m[0]"
              class="nav-item sub-nav"
              :title="m[1]"
              ><span class="nav-label">{{ m[1] }}</span
              ><span class="short-nav">{{ shortNames[m[0] || ""] }}</span></router-link
            >
          </div>
        </section>
        <section class="nav-section">
          <button
            id="system-menu-toggle"
            class="nav-group"
            :class="{
              'has-active-child':
                route.path.startsWith('/system/') || route.path === '/settings',
            }"
            type="button"
            :aria-expanded="systemExpanded"
            aria-controls="system-submenu"
            title="系统管理"
            @click="systemExpanded = !systemExpanded"
          >
            <Settings :size="16" /><span class="nav-label">系统管理</span>
            <ChevronDown
              class="nav-group-chevron"
              :class="{ 'is-closed': !systemExpanded }"
              :size="16"
              aria-hidden="true"
            />
          </button>
          <div id="system-submenu" v-show="systemExpanded">
            <router-link
              v-for="item in systemNav"
              :key="item.to"
              :to="item.to"
              class="nav-item sub-nav system-sub-nav"
              :title="item.label"
              ><component :is="item.icon" :size="16" /><span class="nav-label">{{
                item.label
              }}</span></router-link
            >
          </div>
        </section>
      </nav>
      <button
        class="collapse-btn"
        aria-label="切换菜单宽度"
        @click="collapsed = !collapsed"
      >
        <Menu :size="18" /><span class="nav-label">收起菜单</span>
      </button>
    </aside>
    <main class="main-area" id="workspace" tabindex="-1">
      <header class="topbar">
        <div>
          <span class="crumb">运营管理</span><span class="crumb-sep">/</span
          ><strong>{{ title }}</strong>
        </div>
        <div class="user-menu">
          <span class="avatar">{{
            auth.user?.display_name.slice(0, 1)
          }}</span><span
            >{{ auth.user?.display_name }} <small>{{ role }}</small></span
          ><button
            class="icon-button"
            aria-label="退出登录"
            title="退出登录"
            @click="logout"
          >
            <LogOut :size="16" />
          </button>
        </div>
      </header>
      <div class="content"><router-view /></div>
    </main>
  </div>
</template>
