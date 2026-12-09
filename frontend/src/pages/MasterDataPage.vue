<script setup lang="ts">
import { computed, ref, watch, onMounted } from "vue";
import { useRoute } from "vue-router";
import { ElMessageBox, ElMessage } from "element-plus";
import { api, messageOf } from "../app/api";
import { useAuth } from "../app/auth";
import { useList } from "../composables/list";
import ReferenceSelect from "../components/ReferenceSelect.vue";
import SourceSelect from "../components/SourceSelect.vue";
import ExportButton from "../components/ExportButton.vue";
import ImportPanel from "../components/ImportPanel.vue";
const route = useRoute(),
  auth = useAuth(),
  resource = computed(() => String(route.params.resource));
const { rows, total, busy, loaded, error, filters, page, load, search, reset } =
  useList(() => resource.value, { q: "", active: "" });
const meta = ref<any>(null),
  edit = ref(false),
  saving = ref(false),
  form = ref<Record<string, any>>({}),
  selected = ref<any>(null),
  formError = ref("");
const title = computed(() => meta.value?.title || "基础资料"),
  canWrite = computed(() => !meta.value?.manager_only || auth.manager);
const names = ref<Record<string, string>>({});
async function catalog() {
  try {
    meta.value = (await api.get("/catalog")).data[resource.value];
  } catch (e) {
    error.value = messageOf(e);
  }
}
async function displayRefs() {
  for (const row of rows.value)
    for (const f of meta.value?.fields || []) {
      if (f.ref && row[f.key] && !names.value[row[f.key]]) {
        try {
          const { data } = await api.get(`/${f.ref}/${row[f.key]}`);
          names.value[data.id] = data.name || data.short_name;
        } catch {
          names.value[row[f.key]] = "已删除";
        }
      }
    }
}
function open(row: any = null) {
  selected.value = row;
  formError.value = "";
  form.value = Object.fromEntries(
    (meta.value?.fields || []).map((f: any) => [f.key, row?.[f.key] ?? ""]),
  );
  if (row) form.value.is_active = row.is_active;
  edit.value = true;
}
async function save() {
  saving.value = true;
  formError.value = "";
  try {
    const path = `/${resource.value}`;
    if (selected.value)
      await api.patch(`${path}/${selected.value.id}`, {
        ...form.value,
        version: selected.value.version,
      });
    else await api.post(path, form.value);
    ElMessage.success("资料已保存");
    edit.value = false;
    await load();
  } catch (e) {
    formError.value = messageOf(e);
  } finally {
    saving.value = false;
  }
}
async function remove(row: any) {
  try {
    await ElMessageBox.confirm(
      `删除“${row.name || row.short_name || row.style_code || "这条资料"}”后将保留操作日志。被业务引用的资料通常只能停用。`,
      "删除资料",
      {
        confirmButtonText: "删除资料",
        cancelButtonText: "保留资料",
        type: "warning",
      },
    );
    await api.delete(`/${resource.value}/${row.id}`, {
      params: { version: row.version },
    });
    ElMessage.success("资料已删除");
    load();
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error({ message: messageOf(e), duration: 0, showClose: true });
  }
}
watch(
  () => route.params.resource,
  () => {
    meta.value = null;
    edit.value = false;
    catalog();
  },
);
watch([rows, meta], displayRefs);
onMounted(catalog);
</script>
<template>
  <div class="page">
    <div class="page-heading">
      <div>
        <h1>{{ title }}</h1>
        <p>资料停用后，历史关联仍可查看</p>
      </div>
      <div class="heading-actions">
        <ExportButton :resource="resource" :filters="filters" /><ImportPanel
          v-if="canWrite"
          :resource="resource"
          @complete="load"
        /><el-button v-if="canWrite" type="primary" @click="open()"
          >新增{{ title }}</el-button
        >
      </div>
    </div>
    <section class="filter-panel">
      <el-input
        v-model="filters.q"
        aria-label="搜索名称或编码"
        placeholder="搜索名称或编码"
        clearable
        @keyup.enter="search()"
      /><el-select
        v-model="filters.active"
        placeholder="启停状态"
        aria-label="启停状态"
        clearable
        ><el-option label="启用" value="true" /><el-option
          label="停用"
          value="false" /></el-select
      ><el-button type="primary" @click="search()">查询</el-button
      ><el-button @click="reset">重置</el-button>
    </section>
    <el-alert v-if="error" :title="error" type="error" :closable="false"
      ><el-button link @click="load">重新加载</el-button></el-alert
    >
    <section class="table-panel">
      <el-table :data="rows" v-loading="busy" row-key="id"
        ><el-table-column
          v-for="f in meta?.fields || []"
          :key="f.key"
          :label="f.label"
          min-width="150"
          :align="f.kind === 'money' ? 'right' : 'left'"
          ><template #default="s"
            ><span :class="{ money: f.kind === 'money' }">{{
              f.ref ? names[s.row[f.key]] || "—" : (s.row[f.key] ?? "—")
            }}</span></template
          ></el-table-column
        ><el-table-column label="状态" width="90"
          ><template #default="s"
            ><el-tag :type="s.row.is_active ? 'success' : 'info'">{{
              s.row.is_active ? "启用" : "停用"
            }}</el-tag></template
          ></el-table-column
        ><el-table-column v-if="canWrite" label="操作" width="120" fixed="right"
          ><template #default="s"
            ><el-button link type="primary" @click="open(s.row)">编辑</el-button
            ><el-button link type="danger" @click="remove(s.row)"
              >删除</el-button
            ></template
          ></el-table-column
        ><template #empty
          ><div class="empty-state" v-if="loaded && !error">
            <strong>{{
              filters.q || filters.active
                ? "没有符合条件的资料"
                : `暂无${title}`
            }}</strong><span>可以调整筛选，或维护新的基础资料。</span
            ><el-button v-if="filters.q || filters.active" @click="reset"
              >清除筛选</el-button
            ><el-button v-else-if="canWrite" type="primary" @click="open()"
              >新增{{ title }}</el-button
            >
          </div>
          <span v-else>{{
            busy ? "正在加载资料…" : "资料尚未加载"
          }}</span></template
        ></el-table
      >
      <div class="table-footer">
        <span>共 {{ total }} 条资料</span
        ><el-pagination
          v-model:current-page="page"
          :total="total"
          :page-size="20"
          layout="prev, pager, next"
          @current-change="search(false)"
        />
      </div>
    </section>
    <el-dialog
      class="floating-dialog"
      align-center
      append-to-body
      v-model="edit"
      :title="selected ? `编辑${title}` : `新增${title}`"
      width="480px"
      :close-on-click-modal="false"
      ><form class="edit-form" @submit.prevent="save">
        <el-alert
          v-if="formError"
          :title="formError"
          type="error"
          :closable="false"
          role="alert"
        /><label v-for="f in meta?.fields || []" :key="f.key"
          >{{ f.label }}{{ f.required ? "" : "（选填）"
          }}<el-select
            v-if="f.kind === 'select'"
            v-model="form[f.key]"
            :aria-label="f.label"
            ><el-option
              v-for="o in f.options"
              :key="o"
              :label="o"
              :value="o" /></el-select
          ><ReferenceSelect
            v-else-if="f.ref"
            v-model="form[f.key]"
            :resource="f.ref"
            :label="f.label"
            :required="f.required" /><SourceSelect
            v-else-if="
              resource === 'prices' &&
              (f.key === 'style_code' || f.key === 'properties_value')
            "
            v-model="form[f.key]"
            :kind="f.key"
            :style-code="form.style_code"
            :disabled="
              !!selected || (f.key === 'properties_value' && !form.style_code)
            "
            @update:model-value="
              f.key === 'style_code' && (form.properties_value = '')
            " /><el-input
            v-else
            v-model="form[f.key]"
            :type="f.kind === 'date' ? 'date' : 'text'"
            :inputmode="f.kind === 'money' ? 'decimal' : 'text'"
            :aria-label="f.label"
            :disabled="
              !!selected &&
              resource === 'prices' &&
              meta.identity.includes(f.key)
            " /></label
        ><label v-if="selected"
          >启用状态<el-switch
            v-model="form.is_active"
            active-text="启用"
            inactive-text="停用" /></label
        ><el-alert
          v-if="resource === 'prices'"
          title="价格新增、修改或停用仅重新匹配当前自然月入库；采购价格必须大于 0，最多两位小数。"
          type="info"
          :closable="false"
        /><el-button type="primary" native-type="submit" :loading="saving"
          >保存资料</el-button
        >
      </form></el-dialog
    >
  </div>
</template>
