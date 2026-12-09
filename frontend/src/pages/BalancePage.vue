<script setup lang="ts">
import { ref } from "vue";
import ReferenceSelect from "../components/ReferenceSelect.vue";
import { api, messageOf } from "../app/api";
const account = ref(""),
  date = ref(""),
  balance = ref<any>(null),
  busy = ref(false),
  error = ref("");
async function query() {
  error.value = "";
  if (!account.value || !date.value) {
    error.value = "请选择资金账户和查询日期";
    return;
  }
  busy.value = true;
  try {
    balance.value = (
      await api.get(`/accounts/${account.value}/balance`, {
        params: { date: date.value },
      })
    ).data;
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
        <h1>账户余额</h1>
        <p>按实际收付款日期计算有效流水，包含期初余额</p>
      </div>
    </div>
    <form class="filter-panel" @submit.prevent="query">
      <ReferenceSelect
        v-model="account"
        resource="accounts"
        label="资金账户"
      /><el-date-picker
        v-model="date"
        type="date"
        value-format="YYYY-MM-DD"
        placeholder="查询日期"
        aria-label="余额查询日期"
      /><el-button native-type="submit" type="primary" :loading="busy"
        >查询余额</el-button
      >
    </form>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <section v-if="balance" class="table-panel balance-panel">
      <h2>{{ balance.short_name }}</h2>
      <p>{{ balance.date }} 截止余额</p>
      <strong class="balance-value money">¥ {{ balance.balance }}</strong
      ><el-descriptions :column="1" border
        ><el-descriptions-item label="系统启用日">{{
          balance.activation_date
        }}</el-descriptions-item
        ><el-descriptions-item label="期初余额">{{
          balance.opening_balance
        }}</el-descriptions-item
        ><el-descriptions-item label="累计收入">{{
          balance.income_amount
        }}</el-descriptions-item
        ><el-descriptions-item label="累计支出">{{
          balance.expense_amount
        }}</el-descriptions-item></el-descriptions
      >
    </section>
    <div v-else class="empty-state">
      <strong>选择账户查看余额</strong
      ><span>查询日期可选系统启用日至今天。</span>
    </div>
  </div>
</template>
