<script setup lang="ts">
import { ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useAuth } from "../app/auth";
import { messageOf } from "../app/api";
const router = useRouter(),
  route = useRoute(),
  auth = useAuth(),
  username = ref(""),
  password = ref(""),
  busy = ref(false),
  error = ref("");
async function submit() {
  error.value = "";
  if (!username.value || !password.value) {
    error.value = "请输入用户名和密码";
    return;
  }
  busy.value = true;
  try {
    await auth.login(username.value, password.value);
    const target = String(route.query.redirect || "/purchase-in");
    await router.replace(
      target.startsWith("/") && !target.startsWith("//")
        ? target
        : "/purchase-in",
    );
  } catch (e) {
    error.value = messageOf(e);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <main class="login-page">
    <section class="login-panel">
      <div class="login-brand">
        <span class="brand-mark">L</span><span>运营分析系统</span>
      </div>
      <h1>欢迎回来</h1>
      <p class="login-subtitle">登录后继续处理运营数据</p>
      <el-alert
        v-if="error"
        :title="error"
        type="error"
        :closable="false"
        role="alert"
      />
      <form @submit.prevent="submit">
        <label
          >用户名<input
            v-model.trim="username"
            autocomplete="username"
            autofocus
            placeholder="请输入用户名"
            required /></label
        ><label
          >密码<input
            v-model="password"
            type="password"
            autocomplete="current-password"
            placeholder="请输入密码"
            required /></label
        ><button
          class="primary-button login-submit"
          :disabled="busy"
          :aria-busy="busy"
        >
          {{ busy ? "正在登录…" : "登录" }}
        </button>
      </form>
      <p class="login-help">账号由系统主管创建。如遇问题，请联系管理员。</p>
    </section>
  </main>
</template>
