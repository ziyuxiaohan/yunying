<script setup lang="ts">
import { computed, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { api, createUuid, messageOf } from "../app/api";
import { useAuth } from "../app/auth";
import { useList } from "../composables/list";
import ReferenceSelect from "../components/ReferenceSelect.vue";
import ExportButton from "../components/ExportButton.vue";
const auth = useAuth(),
  { rows, total, busy, loaded, error, filters, page, load, search, reset } =
    useList(() => "ledger", {
      q: "",
      date_from: "",
      date_to: "",
      entry_from: "",
      entry_to: "",
      account_id: "",
      subject_id: "",
      detail_id: "",
      direction_type: "",
      expense_attribution: "",
      shop_id: "",
      operator_id: "",
      reference_no: "",
      amount_min: "",
      amount_max: "",
      created_by: "",
      status: "",
    });
const advanced = ref(false),
  drawer = ref(false),
  saving = ref(false),
  formError = ref(""),
  selected = ref<any>(null);
function empty() {
  return {
    key: createUuid(),
    data: {
      account_id: "",
      subject_id: "",
      detail_id: "",
      income_amount: "",
      expense_amount: "",
      entry_date: "",
      actual_date: "",
      expense_attribution: "",
      shop_id: "",
      operator_id: "",
      content: "",
      reference_no: "",
    } as Record<string, any>,
    error: "",
    success: false,
  };
}
const drafts = ref([empty()]),
  isBatch = ref(false);
const maySave = computed(() => drafts.value.some((r) => !r.success));
function open(row: any = null, batch = false) {
  selected.value = row;
  isBatch.value = batch;
  formError.value = "";
  drafts.value = [empty()];
  if (row)
    drafts.value[0]!.data = Object.fromEntries(
      Object.keys(empty().data).map((k) => [k, row[k] ?? ""]),
    );
  drawer.value = true;
}
function clearAllocation(data: Record<string, any>) {
  if (data.income_amount !== "") {
    data.expense_attribution = "";
    data.shop_id = "";
    data.operator_id = "";
  }
  if (data.expense_attribution !== "指定") {
    data.shop_id = "";
    data.operator_id = "";
  }
}
async function save() {
  saving.value = true;
  formError.value = "";
  try {
    if (selected.value) {
      await api.patch("/ledger/" + selected.value.id, {
        ...drafts.value[0]!.data,
        version: selected.value.version,
      });
      ElMessage.success("流水已修改");
      drawer.value = false;
    } else {
      const pending = drafts.value.filter((r) => !r.success);
      const { data } = await api.post("/ledger/bulk", {
        rows: pending.map((r) => ({ key: r.key, data: r.data })),
      });
      for (const r of data.results) {
        const target = drafts.value.find((d) => d.key === r.key);
        if (target) {
          target.success = r.success;
          target.error = r.error || "";
        }
      }
      if (drafts.value.every((r) => r.success)) {
        ElMessage.success("流水已录入");
        drawer.value = false;
      } else
        formError.value = "部分行未录入。成功行已保存，请修正错误行后重试。";
    }
    await load();
  } catch (e) {
    formError.value = messageOf(e);
  } finally {
    saving.value = false;
  }
}
async function voidRow(row: any, deleted = false) {
  try {
    await ElMessageBox.confirm(
      `将${deleted ? "删除" : "作废"}“${row.content}”。该流水不再计入账户余额，原始内容保留在操作日志。`,
      `${deleted ? "删除" : "作废"}流水`,
      {
        confirmButtonText: deleted ? "删除流水" : "作废流水",
        cancelButtonText: "保留流水",
        type: "warning",
      },
    );
    if (deleted)
      await api.delete("/ledger/" + row.id, {
        params: { version: row.version },
      });
    else await api.post(`/ledger/${row.id}/void`, { version: row.version });
    ElMessage.success("流水已处理");
    load();
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error({ message: messageOf(e), duration: 0, showClose: true });
  }
}
</script>
<template>
  <div class="page">
    <div class="page-heading">
      <div>
        <h1>记账管理</h1>
        <p>仅录入已实际收付的流水，收入和支出恰填一项</p>
      </div>
      <div class="heading-actions">
        <ExportButton resource="ledger" :filters="filters" /><el-button
          @click="open(null, true)"
          >批量录入</el-button
        ><el-button type="primary" @click="open()">新增流水</el-button>
      </div>
    </div>
    <section class="filter-panel">
      <el-input
        v-model="filters.q"
        aria-label="搜索流水内容"
        placeholder="搜索流水内容"
        clearable
        @keyup.enter="search()"
      /><ReferenceSelect
        v-model="filters.account_id"
        resource="accounts"
        label="资金账户"
      /><el-date-picker
        v-model="filters.date_from"
        type="date"
        value-format="YYYY-MM-DD"
        placeholder="实际日期起"
        aria-label="实际日期起"
      /><el-date-picker
        v-model="filters.date_to"
        type="date"
        value-format="YYYY-MM-DD"
        placeholder="实际日期止"
        aria-label="实际日期止"
      /><el-button type="primary" @click="search()">查询</el-button
      ><el-button @click="reset">重置</el-button
      ><el-button link @click="advanced = !advanced">{{
        advanced ? "收起筛选" : "更多筛选"
      }}</el-button>
      <div v-if="advanced" class="advanced-filters">
        <el-date-picker
          v-model="filters.entry_from"
          type="date"
          value-format="YYYY-MM-DD"
          placeholder="入账日期起"
        /><el-date-picker
          v-model="filters.entry_to"
          type="date"
          value-format="YYYY-MM-DD"
          placeholder="入账日期止"
        /><ReferenceSelect
          v-model="filters.subject_id"
          resource="subjects"
          label="会计科目"
        /><ReferenceSelect
          v-model="filters.detail_id"
          resource="subject-details"
          label="二级明细"
          :filters="
            filters.subject_id ? { subject_id: filters.subject_id } : {}
          "
        /><el-select
          v-model="filters.direction_type"
          clearable
          placeholder="收支类型"
          ><el-option label="收入" value="income" /><el-option
            label="支出"
            value="expense" /></el-select
        ><el-select
          v-model="filters.expense_attribution"
          clearable
          placeholder="费用归属"
          ><el-option label="分摊" value="分摊" /><el-option
            label="指定"
            value="指定" /></el-select
        ><ReferenceSelect
          v-model="filters.shop_id"
          resource="shops"
          label="店铺"
        /><ReferenceSelect
          v-model="filters.operator_id"
          resource="operators"
          label="运营"
        /><el-input
          v-model="filters.reference_no"
          placeholder="单据号"
        /><el-input
          v-model="filters.amount_min"
          placeholder="最小金额"
          inputmode="decimal"
        /><el-input
          v-model="filters.amount_max"
          placeholder="最大金额"
          inputmode="decimal"
        /><ReferenceSelect
          v-model="filters.created_by"
          resource="user-options"
          label="录入人"
        /><el-select v-model="filters.status" clearable placeholder="记录状态"
          ><el-option label="有效" value="valid" /><el-option
            label="作废"
            value="void"
        /></el-select>
      </div>
    </section>
    <el-alert v-if="error" :title="error" type="error" :closable="false"
      ><el-button link @click="load">重新加载</el-button></el-alert
    >
    <section class="table-panel">
      <el-table :data="rows" v-loading="busy" row-key="id"
        ><el-table-column
          prop="content"
          label="内容"
          min-width="190"
          show-overflow-tooltip
        /><el-table-column
          prop="actual_date"
          label="实际日期"
          width="120"
        /><el-table-column
          prop="entry_date"
          label="入账日期"
          width="120"
        /><el-table-column
          prop="account_name"
          label="资金账户"
          min-width="140"
        /><el-table-column
          prop="subject_name"
          label="会计科目"
          min-width="120"
        /><el-table-column
          prop="detail_name"
          label="二级明细"
          min-width="120"
        /><el-table-column label="收入" align="right" width="130"
          ><template #default="s"
            ><span class="money income">{{
              s.row.income_amount ?? "—"
            }}</span></template
          ></el-table-column
        ><el-table-column label="支出" align="right" width="130"
          ><template #default="s"
            ><span class="money expense">{{
              s.row.expense_amount ?? "—"
            }}</span></template
          ></el-table-column
        ><el-table-column
          prop="expense_attribution"
          label="费用归属"
          width="100"
        /><el-table-column
          prop="shop_name"
          label="店铺"
          min-width="120"
        /><el-table-column
          prop="operator_name"
          label="运营"
          min-width="100"
        /><el-table-column
          prop="reference_no"
          label="单据号"
          min-width="130"
        /><el-table-column
          prop="created_by_name"
          label="录入人"
          width="110"
        /><el-table-column label="状态" width="90"
          ><template #default="s"
            ><el-tag :type="s.row.status === 'valid' ? 'success' : 'info'">{{
              s.row.status === "valid" ? "有效" : "作废"
            }}</el-tag></template
          ></el-table-column
        ><el-table-column label="操作" width="150" fixed="right"
          ><template #default="s"
            ><template v-if="s.row.status === 'valid'"
              ><el-button
                v-if="auth.manager"
                link
                type="primary"
                @click="open(s.row)"
                >修改</el-button
              ><el-dropdown
                v-if="auth.manager || s.row.created_by === auth.user?.id"
                trigger="click"
                ><el-button link type="danger">处理</el-button
                ><template #dropdown
                  ><el-dropdown-menu
                    ><el-dropdown-item @click="voidRow(s.row)"
                      >作废流水</el-dropdown-item
                    ><el-dropdown-item @click="voidRow(s.row, true)"
                      >删除流水</el-dropdown-item
                    ></el-dropdown-menu
                  ></template
                ></el-dropdown
              ></template
            ><span v-else>—</span></template
          ></el-table-column
        ><template #empty
          ><div class="empty-state" v-if="loaded && !error">
            <strong>没有符合条件的记账流水</strong
            ><span>可清除筛选，或新增实际收付流水。</span
            ><el-button @click="reset">清除筛选</el-button>
          </div>
          <span v-else>{{
            busy ? "正在加载流水…" : "流水尚未加载"
          }}</span></template
        ></el-table
      >
      <div class="table-footer">
        <span>共 {{ total.toLocaleString() }} 条记录</span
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
      :title="selected ? '修改流水' : isBatch ? '批量录入流水' : '新增流水'"
      :width="isBatch ? '1050px' : '520px'"
      :close-on-click-modal="false"
      ><form class="edit-form" @submit.prevent="save">
        <el-alert
          v-if="formError"
          :title="formError"
          type="error"
          :closable="false"
          role="alert"
        /><el-alert
          title="金额最多两位小数，允许正数、负数或 0；收入和支出只能填写一项。实际日期须在系统启用日至今天。"
          type="info"
          :closable="false"
        />
        <section
          v-for="(draft, index) in drafts"
          :key="draft.key"
          class="ledger-draft"
        >
          <div v-if="isBatch" class="draft-title">
            <strong
              >第 {{ index + 1 }} 行
              {{ draft.success ? "· 已录入" : "" }}</strong
            ><el-button
              v-if="!draft.success && drafts.length > 1"
              link
              type="danger"
              @click="drafts.splice(index, 1)"
              >移除此行</el-button
            >
          </div>
          <el-alert
            v-if="draft.error"
            :title="draft.error"
            type="error"
            :closable="false"
          />
          <fieldset :disabled="draft.success">
            <div class="ledger-fields" :class="{ 'batch-fields': isBatch }">
              <label
                >资金账户<ReferenceSelect
                  v-model="draft.data.account_id"
                  resource="accounts"
                  label="资金账户"
                  :disabled="draft.success"
                  required /></label
              ><label
                >会计科目<ReferenceSelect
                  v-model="draft.data.subject_id"
                  resource="subjects"
                  label="会计科目"
                  :disabled="draft.success"
                  required
                  @update:model-value="draft.data.detail_id = ''" /></label
              ><label
                >二级明细<ReferenceSelect
                  v-model="draft.data.detail_id"
                  resource="subject-details"
                  label="二级明细"
                  :disabled="draft.success || !draft.data.subject_id"
                  :filters="{ subject_id: draft.data.subject_id }"
                  required /></label
              ><label
                >入账日期<el-input
                  v-model="draft.data.entry_date"
                  type="date" /></label
              ><label
                >实际日期<el-input
                  v-model="draft.data.actual_date"
                  type="date" /></label
              ><label
                >收入金额（与支出二选一）<el-input
                  v-model="draft.data.income_amount"
                  inputmode="decimal"
                  @change="clearAllocation(draft.data)" /></label
              ><label
                >支出金额（与收入二选一）<el-input
                  v-model="draft.data.expense_amount"
                  inputmode="decimal" /></label
              ><label
                >费用归属（选填）<el-select
                  v-model="draft.data.expense_attribution"
                  clearable
                  :disabled="draft.data.income_amount !== ''"
                  @change="clearAllocation(draft.data)"
                  ><el-option label="分摊" value="分摊" /><el-option
                    label="指定"
                    value="指定" /></el-select></label
              ><label
                >店铺（指定支出必填）<ReferenceSelect
                  v-model="draft.data.shop_id"
                  resource="shops"
                  label="店铺"
                  :disabled="draft.data.expense_attribution !== '指定'"
                  @update:model-value="draft.data.operator_id = ''" /></label
              ><label
                >运营（选填）<ReferenceSelect
                  v-model="draft.data.operator_id"
                  resource="operators"
                  label="运营"
                  :disabled="!draft.data.shop_id"
                  :filters="{ shop_id: draft.data.shop_id }" /></label
              ><label class="field-wide"
                >内容<el-input
                  v-model="draft.data.content"
                  type="textarea"
                  :rows="2"
                  maxlength="2000" /></label
              ><label
                >单据号（选填）<el-input
                  v-model="draft.data.reference_no"
                  maxlength="200"
              /></label>
            </div>
          </fieldset>
        </section>
        <el-button
          v-if="isBatch"
          :disabled="drafts.length >= 100"
          @click="drafts.push(empty())"
          >添加一行</el-button
        ><el-button
          type="primary"
          native-type="submit"
          :loading="saving"
          :disabled="!maySave"
          >{{ selected ? "保存修改" : "录入未成功行" }}</el-button
        >
      </form></el-dialog
    >
  </div>
</template>
