<script setup lang="ts">
import { computed, ref } from "vue";
import { useRoute } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { api, messageOf } from "../app/api";
import { useAuth } from "../app/auth";
import { useList } from "../composables/list";
import ReferenceSelect from "../components/ReferenceSelect.vue";
const route = useRoute(),
  auth = useAuth(),
  resource = computed(() => String(route.params.resource));
const { rows, total, busy, loaded, error, filters, page, load, search, reset } =
  useList(() => resource.value, {
    q: "",
    date_from: "",
    date_to: "",
    actor_id: "",
    action: "",
    entity_type: "",
  });
const title = computed(
  () =>
    ({
      users: "账号管理",
      "audit-events": "操作日志",
      "sync-runs": "同步任务",
      notifications: "系统通知",
      exports: "导出任务",
      imports: "导入任务",
    })[resource.value] || "系统记录",
);
const drawer = ref(false),
  selected = ref<any>(null),
  form = ref<any>({}),
  saving = ref(false),
  formError = ref(""),
  detail = ref<any>(null),
  resetting = ref(false);
const roles = [
  { value: "supervisor", label: "公司主管" },
  { value: "finance_manager", label: "财务负责人" },
  { value: "finance", label: "财务人员" },
];
const resourceTitles: Record<string, string> = {
  "purchase-in": "采购入库",
  ledger: "记账流水",
  suppliers: "供应商",
  prices: "供应商价格",
  accounts: "资金账户",
  subjects: "会计科目",
  "subject-details": "二级明细",
  shops: "店铺",
  operators: "运营人员",
  "shop-operators": "店铺运营关联",
  "business-types": "业务分类",
  users: "账号管理",
  settings: "系统设置",
};
const states: Record<string, string> = {
  pending: "待执行",
  running: "运行中",
  success: "成功",
  failed: "失败",
  incomplete: "不完整",
  partial: "部分成功",
  preview: "待确认",
};
function open(row: any = null) {
  selected.value = row;
  form.value = row
    ? {
        display_name: row.display_name,
        role: row.role,
        is_active: row.is_active,
      }
    : { username: "", display_name: "", role: "finance", password: "" };
  resetting.value = false;
  formError.value = "";
  drawer.value = true;
}
async function save() {
  saving.value = true;
  formError.value = "";
  try {
    if (resetting.value)
      await api.post(`/users/${selected.value.id}/reset-password`, {
        password: form.value.password,
      });
    else if (selected.value)
      await api.patch(`/users/${selected.value.id}`, {
        ...form.value,
        version: selected.value.version,
      });
    else await api.post("/users", form.value);
    drawer.value = false;
    ElMessage.success("账号已更新");
    load();
  } catch (e) {
    formError.value = messageOf(e);
  } finally {
    saving.value = false;
  }
}
async function inspect(row: any) {
  try {
    detail.value = (await api.get(`/${resource.value}/${row.id}`)).data;
  } catch (e) {
    ElMessage.error({ message: messageOf(e), duration: 0, showClose: true });
  }
}
async function retry(row: any) {
  try {
    await ElMessageBox.confirm("将恢复该批次原有范围的同步查询。", "重试同步", {
      confirmButtonText: "重试同步",
      cancelButtonText: "暂不重试",
    });
    await api.post(`/sync-runs/${row.id}/retry`);
    load();
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error({ message: messageOf(e), duration: 0, showClose: true });
  }
}
async function read(row: any) {
  try {
    await api.patch(`/notifications/${row.id}`);
    load();
  } catch (e) {
    error.value = messageOf(e);
  }
}
async function continueImport() {
  saving.value = true;
  try {
    detail.value = (await api.post(`/imports/${detail.value.id}/commit`)).data;
    load();
  } catch (e) {
    ElMessage.error({ message: messageOf(e), duration: 0, showClose: true });
  } finally {
    saving.value = false;
  }
}
</script>
<template>
  <div class="page">
    <div class="page-heading">
      <div>
        <h1>{{ title }}</h1>
        <p>
          {{
            resource === "sync-runs"
              ? "查看同步范围、进度与失败原因"
              : resource === "audit-events"
                ? "记录业务变更前后内容，仅主管和财务负责人可查看"
                : resource === "exports"
                  ? "导出文件生成后保留 24 小时"
                  : "管理系统记录与处理状态"
          }}
        </p>
      </div>
      <div class="heading-actions">
        <el-button :loading="busy" @click="load">刷新</el-button
        ><el-button v-if="resource === 'users'" type="primary" @click="open()"
          >创建账号</el-button
        >
      </div>
    </div>
    <section class="filter-panel">
      <el-input
        v-model="filters.q"
        placeholder="搜索记录"
        aria-label="搜索记录"
        @keyup.enter="search()"
      /><template v-if="resource === 'audit-events'"
        ><el-date-picker
          v-model="filters.date_from"
          value-format="YYYY-MM-DD"
          type="date"
          placeholder="操作日期起" /><el-date-picker
          v-model="filters.date_to"
          value-format="YYYY-MM-DD"
          type="date"
          placeholder="操作日期止" /><ReferenceSelect
          v-model="filters.actor_id"
          resource="user-options"
          label="操作人" /><el-select
          v-model="filters.entity_type"
          clearable
          placeholder="业务模块"
          ><el-option
            v-for="(label, value) in resourceTitles"
            :key="value"
            :label="label"
            :value="value" /></el-select
        ><el-input
          v-model="filters.action"
          placeholder="操作动作（精确）" /></template
      ><el-button type="primary" @click="search()">查询</el-button
      ><el-button @click="reset">重置</el-button>
    </section>
    <el-alert v-if="error" :title="error" type="error" :closable="false"
      ><el-button link @click="load">重试</el-button></el-alert
    >
    <section class="table-panel">
      <el-table :data="rows" v-loading="busy" row-key="id">
        <template v-if="resource === 'imports'"
          ><el-table-column label="资料类型" min-width="140"
            ><template #default="s">{{
              resourceTitles[s.row.resource] || s.row.resource
            }}</template></el-table-column
          ><el-table-column
            prop="created_at"
            label="上传时间"
            min-width="190"
          /><el-table-column label="状态" width="110"
            ><template #default="s">{{
              states[s.row.status] || s.row.status
            }}</template></el-table-column
          ><el-table-column
            prop="row_count"
            label="总行数"
            width="100"
          /><el-table-column
            prop="success_count"
            label="成功行"
            width="100"
          /><el-table-column
            prop="error_count"
            label="错误行"
            width="100"
          /><el-table-column label="操作" width="140"
            ><template #default="s"
              ><el-button link type="primary" @click="inspect(s.row)"
                >查看与继续</el-button
              ></template
            ></el-table-column
          ></template
        >
        <template v-else-if="resource === 'users'"
          ><el-table-column
            prop="username"
            label="用户名"
            min-width="140"
          /><el-table-column
            prop="display_name"
            label="姓名"
            min-width="130"
          /><el-table-column label="角色" min-width="130"
            ><template #default="s">{{
              roles.find((r) => r.value === s.row.role)?.label
            }}</template></el-table-column
          ><el-table-column label="状态" width="100"
            ><template #default="s"
              ><el-tag :type="s.row.is_active ? 'success' : 'info'">{{
                s.row.is_active ? "启用" : "停用"
              }}</el-tag></template
            ></el-table-column
          ><el-table-column label="操作" width="180"
            ><template #default="s"
              ><el-button link type="primary" @click="open(s.row)"
                >编辑</el-button
              ><el-button
                link
                @click="
                  open(s.row);
                  resetting = true;
                  form = { password: '' };
                "
                >重置密码</el-button
              ></template
            ></el-table-column
          ></template
        >
        <template v-else-if="resource === 'sync-runs'"
          ><el-table-column
            prop="begin_at"
            label="同步起点"
            min-width="190"
          /><el-table-column
            prop="end_at"
            label="同步终点"
            min-width="190"
          /><el-table-column label="查询依据" width="110"
            ><template #default="s">{{
              s.row.date_type === 2 ? "入库时间" : "修改时间"
            }}</template></el-table-column
          ><el-table-column label="状态" width="110"
            ><template #default="s"
              ><el-tag
                :type="
                  s.row.status === 'success'
                    ? 'success'
                    : s.row.status === 'failed'
                      ? 'danger'
                      : 'warning'
                "
                >{{ states[s.row.status] || s.row.status }}</el-tag
              ></template
            ></el-table-column
          ><el-table-column
            prop="attempt"
            label="尝试次数"
            width="90"
          /><el-table-column label="进度" min-width="140"
            ><template #default="s"
              >{{ s.row.progress.documents || 0 }} 单 /
              {{ s.row.progress.items || 0 }} 行</template
            ></el-table-column
          ><el-table-column
            prop="error"
            label="失败原因"
            min-width="210"
          /><el-table-column label="操作" width="130"
            ><template #default="s"
              ><el-button link type="primary" @click="inspect(s.row)"
                >详情</el-button
              ><el-button
                v-if="
                  auth.manager &&
                  ['failed', 'incomplete'].includes(s.row.status)
                "
                link
                @click="retry(s.row)"
                >重试</el-button
              ></template
            ></el-table-column
          ></template
        >
        <template v-else-if="resource === 'audit-events'"
          ><el-table-column
            prop="actor_name"
            label="操作人"
            width="120"
          /><el-table-column
            prop="action"
            label="动作"
            width="140"
          /><el-table-column
            prop="entity_type"
            label="对象类型"
            min-width="140"
          /><el-table-column
            prop="created_at"
            label="操作时间"
            min-width="210"
          /><el-table-column label="操作" width="100"
            ><template #default="s"
              ><el-button link type="primary" @click="inspect(s.row)"
                >变更内容</el-button
              ></template
            ></el-table-column
          ></template
        >
        <template v-else-if="resource === 'notifications'"
          ><el-table-column
            prop="message"
            label="通知内容"
            min-width="300"
          /><el-table-column
            prop="created_at"
            label="时间"
            min-width="190"
          /><el-table-column label="状态" width="100"
            ><template #default="s">{{
              s.row.is_read ? "已读" : "未读"
            }}</template></el-table-column
          ><el-table-column label="操作" width="110"
            ><template #default="s"
              ><el-button
                v-if="!s.row.is_read"
                link
                type="primary"
                @click="read(s.row)"
                >标为已读</el-button
              ></template
            ></el-table-column
          ></template
        >
        <template v-else-if="resource === 'exports'"
          ><el-table-column label="数据类型" min-width="140"
            ><template #default="s">{{
              resourceTitles[s.row.resource] || s.row.resource
            }}</template></el-table-column
          ><el-table-column
            prop="created_at"
            label="创建时间"
            min-width="190"
          /><el-table-column label="状态" width="120"
            ><template #default="s">{{
              states[s.row.status] || s.row.status
            }}</template></el-table-column
          ><el-table-column
            prop="error"
            label="提示"
            min-width="200"
          /><el-table-column label="操作" width="120"
            ><template #default="s"
              ><a
                v-if="s.row.status === 'success'"
                :href="`/api/v1/exports/${s.row.id}/download`"
                >下载 Excel</a
              ><span v-else>—</span></template
            ></el-table-column
          ></template
        >
        <template #empty
          ><div class="empty-state" v-if="loaded && !error">
            <strong>暂无{{ title }}</strong
            ><span>记录产生后会显示在这里，可稍后刷新。</span>
          </div>
          <span v-else>记录尚未加载</span></template
        ></el-table
      >
      <div class="table-footer">
        <span>共 {{ total }} 条记录</span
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
      v-model="drawer"
      :title="resetting ? '重置密码' : selected ? '编辑账号' : '创建账号'"
      width="480px"
      :close-on-click-modal="false"
      ><form class="edit-form" @submit.prevent="save">
        <el-alert
          v-if="formError"
          :title="formError"
          type="error"
          :closable="false"
        /><template v-if="!resetting"
          ><label v-if="!selected"
            >用户名<el-input
              v-model="form.username"
              autocomplete="off"
              maxlength="80" /></label
          ><label
            >姓名<el-input v-model="form.display_name" maxlength="100" /></label
          ><label
            >角色<el-select v-model="form.role"
              ><el-option
                v-for="r in roles"
                :key="r.value"
                :label="r.label"
                :value="r.value" /></el-select></label
          ><label v-if="selected"
            >启用状态<el-switch
              v-model="form.is_active"
              active-text="启用"
              inactive-text="停用" /></label></template
        ><label v-if="!selected || resetting"
          >密码<el-input
            v-model="form.password"
            type="password"
            show-password
            autocomplete="new-password"
          /><small>8–128 位，包含大写、小写字母和数字</small></label
        ><el-button type="primary" native-type="submit" :loading="saving">{{
          resetting ? "重置密码" : "保存账号"
        }}</el-button>
      </form></el-dialog
    ><el-dialog
      class="floating-dialog"
      align-center
      append-to-body
      :model-value="!!detail"
      @close="detail = null"
      title="记录详情"
      width="680px"
    >
      <template v-if="resource === 'imports' && detail"
        ><p>
          共 {{ detail.rows.length }} 行，确认后合法行逐行保存，错误行跳过。
        </p>
        <el-button
          v-if="['preview', 'running'].includes(detail.status)"
          type="primary"
          :loading="saving"
          @click="continueImport"
          >确认继续导入合法行</el-button
        ></template
      >
      <pre class="json-detail">{{ JSON.stringify(detail, null, 2) }}</pre>
    </el-dialog>
  </div>
</template>
