<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import { api, messageOf } from "../app/api";
import { useAuth } from "../app/auth";
const props = defineProps<{
    resource: string;
    filters?: Record<string, string>;
  }>(),
  busy = ref(false),
  auth = useAuth(),
  router = useRouter();
async function run() {
  busy.value = true;
  try {
    await api.post("/exports", {
      resource: props.resource,
      filters: props.filters || {},
    });
    ElMessage.success("导出任务已创建，可在导出任务页下载");
    router.push("/system/exports");
  } catch (e) {
    ElMessage.error({ message: messageOf(e), duration: 0, showClose: true });
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <el-button v-if="auth.manager" :loading="busy" @click="run"
    >导出 Excel</el-button
  >
</template>
