<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api, messageOf } from "../app/api";
import { useAuth } from "../app/auth";
import { ElMessage } from "element-plus";
const auth = useAuth(),
  date = ref(""),
  current = ref(""),
  next = ref(""),
  busy = ref(false),
  error = ref("");
onMounted(async () => {
  try {
    date.value = (await api.get("/settings")).data.activation?.date || "";
  } catch (e) {
    error.value = messageOf(e);
  }
});
async function activate() {
  busy.value = true;
  error.value = "";
  try {
    await api.patch("/settings/activation", { date: date.value });
    ElMessage.success("系统启用日已保存");
  } catch (e) {
    error.value = messageOf(e);
  } finally {
    busy.value = false;
  }
}
async function password() {
  busy.value = true;
  error.value = "";
  try {
    await api.post("/auth/change-password", {
      current_password: current.value,
      new_password: next.value,
    });
    auth.clear();
    location.assign("/login");
  } catch (e) {
    error.value = messageOf(e);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <div class="page">
    <div class="page-heading">
      <div>
        <h1>系统设置</h1>
        <p>维护个人密码及系统启用日期</p>
      </div>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <section v-if="auth.manager" class="settings-panel">
      <h2>系统启用日</h2>
      <p>期初基准日为启用日前一天；已有流水后不可更改启用日。</p>
      <form @submit.prevent="activate">
        <label>启用日期<el-input v-model="date" type="date" required /></label
        ><el-button type="primary" native-type="submit" :loading="busy"
          >保存启用日</el-button
        >
      </form>
    </section>
    <section class="settings-panel">
      <h2>修改密码</h2>
      <p>8–128 位，包含大写、小写字母和数字。修改后需重新登录。</p>
      <form @submit.prevent="password">
        <label
          >当前密码<el-input
            v-model="current"
            type="password"
            autocomplete="current-password"
            required /></label
        ><label
          >新密码<el-input
            v-model="next"
            type="password"
            autocomplete="new-password"
            show-password
            required /></label
        ><el-button type="primary" native-type="submit" :loading="busy"
          >修改密码</el-button
        >
      </form>
    </section>
  </div>
</template>
