<script setup lang="ts">
import { ref } from "vue";
import { api, messageOf } from "../app/api";
import { useList } from "../composables/list";
import ReferenceSelect from "../components/ReferenceSelect.vue";
import ExportButton from "../components/ExportButton.vue";
const { rows, total, busy, loaded, error, filters, page, load, search, reset } =
  useList(() => "purchase-in", {
    q: "",
    date_from: "",
    date_to: "",
    price_status: "",
    supplier_id: "",
    style_code: "",
    source_status: "",
    business_type_id: "",
  });
const detail = ref<any>(null),
  detailError = ref(""),
  detailBusy = ref(false),
  visible = ref(false);
const status: Record<string, string> = {
  Confirmed: "已入库",
  WaitConfirm: "待入库",
  Delete: "作废",
  Cancelled: "取消",
  OuterConfirming: "外部确认中",
  Archive: "Archive（待核）",
};
async function open(row: any) {
  visible.value = true;
  detail.value = null;
  detailError.value = "";
  detailBusy.value = true;
  try {
    detail.value = (await api.get(`/purchase-in/${row.id}`)).data;
  } catch (e) {
    detailError.value = messageOf(e);
  } finally {
    detailBusy.value = false;
  }
}
</script>
<template>
  <div class="page">
    <div class="page-heading">
      <div>
        <h1>采购入库</h1>
        <p>按供应商、款式和规格匹配价格，保留接口与计价原值</p>
      </div>
      <div class="heading-actions">
        <ExportButton resource="purchase-in" :filters="filters" /><el-button
          :loading="busy"
          @click="load"
          >刷新</el-button
        >
      </div>
    </div>
    <section class="filter-panel">
      <el-input
        v-model="filters.q"
        placeholder="搜索单号、款式、商品"
        aria-label="搜索单号、款式、商品"
        clearable
        @keyup.enter="search()"
      /><ReferenceSelect
        v-model="filters.supplier_id"
        resource="suppliers"
        label="供应商"
      /><el-input
        v-model="filters.style_code"
        placeholder="款式编号（精确）"
        aria-label="款式编号"
      /><el-date-picker
        v-model="filters.date_from"
        type="date"
        value-format="YYYY-MM-DD"
        placeholder="入库日期起"
        aria-label="入库日期起"
      /><el-date-picker
        v-model="filters.date_to"
        type="date"
        value-format="YYYY-MM-DD"
        placeholder="入库日期止"
        aria-label="入库日期止"
      /><el-select
        v-model="filters.source_status"
        clearable
        placeholder="来源状态"
        aria-label="来源状态"
        ><el-option
          v-for="(v, k) in status"
          :key="k"
          :label="v"
          :value="k" /></el-select
      ><el-select
        v-model="filters.price_status"
        clearable
        placeholder="价格确认状态"
        aria-label="价格确认状态"
        ><el-option label="已确认" value="已确认" /><el-option
          label="待确认"
          value="待确认" /></el-select
      ><ReferenceSelect
        v-model="filters.business_type_id"
        resource="business-types"
        label="业务类型"
      /><el-button type="primary" @click="search()">查询</el-button
      ><el-button @click="reset">重置</el-button>
    </section>
    <el-alert v-if="error" :title="error" type="error" :closable="false"
      ><el-button link @click="load">重新加载</el-button></el-alert
    >
    <section class="table-panel">
      <el-table :data="rows" v-loading="busy" row-key="id"
        ><el-table-column label="入仓单号" min-width="155" fixed="left"
          ><template #default="s"
            ><el-button link type="primary" @click="open(s.row)">{{
              s.row.io_id
            }}</el-button></template
          ></el-table-column
        ><el-table-column
          prop="io_date"
          label="入库日期"
          width="120"
        /><el-table-column
          prop="supplier_name"
          label="供应商"
          min-width="170"
        /><el-table-column
          prop="style_code"
          label="款式编号"
          min-width="130"
        /><el-table-column
          prop="properties_value"
          label="颜色及规格"
          min-width="150"
        /><el-table-column
          prop="qty"
          label="数量"
          align="right"
          width="110"
        /><el-table-column
          prop="unit_price"
          label="最终单价"
          align="right"
          width="125"
        /><el-table-column label="计价金额" align="right" width="155"
          ><template #default="s"
            ><span class="money">{{
              s.row.counts_for_valuation ? s.row.amount : "—"
            }}</span
            ><small v-if="!s.row.counts_for_valuation" class="muted block"
              >不参与计价</small
            ></template
          ></el-table-column
        ><el-table-column label="来源状态" width="130"
          ><template #default="s"
            ><el-tag type="info">{{
              status[s.row.source_status] || s.row.source_status + "（未知）"
            }}</el-tag></template
          ></el-table-column
        ><el-table-column label="价格状态" width="110"
          ><template #default="s"
            ><el-tag
              :type="s.row.price_status === '已确认' ? 'success' : 'warning'"
              >{{ s.row.price_status }}</el-tag
            ></template
          ></el-table-column
        ><el-table-column
          prop="price_source"
          label="价格来源"
          width="130"
        /><el-table-column
          prop="business_type"
          label="业务类型"
          width="120"
        /><el-table-column label="来源核对" width="110"
          ><template #default="s">{{
            s.row.source_changed ? "来源已更正" : s.row.mapping_status
          }}</template></el-table-column
        ><template #empty
          ><div v-if="loaded && !error" class="empty-state">
            <strong>{{
              Object.values(filters).some(Boolean)
                ? "没有符合条件的记录"
                : "暂无采购入库记录"
            }}</strong><span>{{
              Object.values(filters).some(Boolean)
                ? "请调整筛选条件后重试。"
                : "同步完成后，采购入库记录会显示在这里。"
            }}</span
            ><el-button
              v-if="Object.values(filters).some(Boolean)"
              @click="reset"
              >清除筛选</el-button
            ><el-button v-else @click="$router.push('/system/sync-runs')"
              >查看同步任务</el-button
            >
          </div>
          <span v-else>{{
            busy ? "正在加载记录…" : "记录尚未加载"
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
      v-model="visible"
      title="入库记录详情"
      width="600px"
      ><el-skeleton v-if="detailBusy" :rows="10" animated /><el-alert
        v-if="detailError"
        :title="detailError"
        type="error"
        :closable="false"
      /><template v-if="detail"
        ><el-alert
          v-if="detail.source_changed"
          title="来源已更正，请结合来源及历史计价版本复核；历史计价快照仍保留。"
          type="warning"
          :closable="false"
        /><el-alert
          v-if="detail.price_status === '待确认'"
          title="接口单价为空或为 0，未匹配适用价格。可在价格表维护本月适用价格；历史月份不因补价重算。"
          type="warning"
          :closable="false"
        />
        <div class="detail-grid">
          <div
            v-for="[key, label] in [
              ['io_id', '入仓单号'],
              ['io_date', '入库日期'],
              ['supplier_name', '供应商'],
              ['supplier_code', '供应商编码'],
              ['style_code', '款式编号'],
              ['supplier_style_code', '供应商款号'],
              ['sku_id', '商品编码'],
              ['name', '商品名称'],
              ['properties_value', '颜色及规格'],
              ['business_type', '业务类型'],
              ['qty', '数量'],
              ['cost_price', '接口入库单价'],
              ['cost_amount_source', '接口来源金额'],
              ['unit_price', '最终单价'],
              ['amount', '计算参考金额（原值）'],
              ['price_source', '价格来源'],
              ['price_status', '价格确认状态'],
            ]"
            :key="key"
          >
            <label>{{ label }}</label><strong>{{ detail[key] ?? "—" }}</strong>
          </div>
          <div>
            <label>来源状态</label
            ><strong>{{
              status[detail.source_status] || detail.source_status
            }}</strong>
          </div>
          <div>
            <label>是否参与计价</label
            ><strong>{{ detail.counts_for_valuation ? "是" : "否" }}</strong>
          </div>
        </div>
        <el-button
          v-if="detail.price_status === '待确认'"
          @click="$router.push('/master/prices')"
          >维护供应商价格</el-button
        >
        <h2 class="section-title">计价变更记录</h2>
        <el-timeline
          ><el-timeline-item
            v-for="v in detail.versions"
            :key="v.id"
            :timestamp="v.created_at"
            >{{ v.reason }}：单价 {{ v.unit_price ?? "未定价" }} / 金额
            {{ v.amount ?? "—" }} /
            {{
              v.counts_for_valuation ? "参与计价" : "不参与计价"
            }}</el-timeline-item
          ></el-timeline
        ></template
      ></el-dialog
    >
  </div>
</template>
