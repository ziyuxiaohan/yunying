<script setup lang="ts">
import { ref } from "vue";
import { api, messageOf } from "../app/api";
const props = defineProps<{ resource: string }>(),
  emit = defineEmits(["complete"]),
  visible = ref(false),
  file = ref<File | null>(null),
  batch = ref<any>(null),
  busy = ref(false),
  error = ref("");
function open() {
  file.value = null;
  batch.value = null;
  error.value = "";
  visible.value = true;
}
async function preview() {
  if (!file.value) {
    error.value = "请选择 .xlsx 文件";
    return;
  }
  busy.value = true;
  error.value = "";
  try {
    const form = new FormData();
    form.append("resource", props.resource);
    form.append("file", file.value);
    batch.value = (await api.post("/imports", form)).data;
  } catch (e) {
    error.value = messageOf(e);
  } finally {
    busy.value = false;
  }
}
async function commit() {
  busy.value = true;
  error.value = "";
  try {
    batch.value = (await api.post(`/imports/${batch.value.id}/commit`)).data;
    emit("complete");
  } catch (e) {
    error.value = messageOf(e);
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <el-button @click="open">导入 Excel</el-button
  ><el-dialog
    class="floating-dialog"
    align-center
    append-to-body
    v-model="visible"
    title="导入基础资料"
    width="760px"
    :close-on-click-modal="!busy"
    ><el-alert
      title="按表头填写资料。合法行将按文件顺序保存，错误行会跳过；预览后确认再导入。"
      type="info"
      :closable="false"
    />
    <p>
      <a :href="`/api/v1/import-templates/${resource}`" download
        >下载导入模板</a
      >
    </p>
    <input
      type="file"
      accept=".xlsx"
      aria-label="选择导入文件"
      @change="
        file = ($event.target as HTMLInputElement).files?.[0] || null;
        batch = null;
      "
    /><el-alert v-if="error" :title="error" type="error" :closable="false" />
    <div class="drawer-actions">
      <el-button :loading="busy" @click="preview">预览文件</el-button
      ><el-button
        v-if="batch && batch.status === 'preview'"
        type="primary"
        :loading="busy"
        @click="commit"
        >确认导入合法行</el-button
      >
    </div>
    <template v-if="batch"
      ><p role="status">
        共 {{ batch.rows.length }} 行；成功
        {{ batch.rows.filter((r: any) => r.state === "success").length }}
        行；错误 {{ batch.rows.filter((r: any) => r.error).length }} 行
      </p>
      <el-table :data="batch.rows" max-height="480"
        ><el-table-column prop="row" label="行号" width="70" /><el-table-column
          prop="action"
          label="操作"
          width="80"
        /><el-table-column label="识别值" min-width="170"
          ><template #default="s">{{
            s.row.identity?.join(" / ") || "—"
          }}</template></el-table-column
        ><el-table-column label="结果" min-width="200"
          ><template #default="s">{{
            s.row.error || (s.row.state === "success" ? "已导入" : "等待确认")
          }}</template></el-table-column
        ></el-table
      ></template
    ></el-dialog
  >
</template>
