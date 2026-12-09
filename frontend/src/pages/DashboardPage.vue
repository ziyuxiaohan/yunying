<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api, messageOf } from "../app/api";
const busy = ref(false),
  loaded = ref(false),
  error = ref(""),
  pending = ref(0),
  notifications = ref<any[]>([]),
  runs = ref<any[]>([]);
async function load() {
  busy.value = true;
  error.value = "";
  try {
    const [p, n, r] = await Promise.all([
      api.get("/purchase-in", {
        params: { price_status: "待确认", page_size: 1 },
      }),
      api.get("/notifications", { params: { is_read: false, page_size: 5 } }),
      api.get("/sync-runs", { params: { page_size: 5 } }),
    ]);
    pending.value = p.data.total;
    notifications.value = n.data.items;
    runs.value = r.data.items;
    loaded.value = true;
  } catch (e) {
    error.value = messageOf(e);
  } finally {
    busy.value = false;
  }
}
const states: Record<string, string> = {
  pending: "待执行",
  running: "运行中",
  success: "成功",
  failed: "失败",
  incomplete: "不完整",
};
onMounted(load);
</script>
<template>
  <div class="page">
    <div class="page-heading">
      <div>
        <h1>工作台</h1>
        <p>查看待处理事项与最近同步结果</p>
      </div>
      <el-button :loading="busy" @click="load">刷新</el-button>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false"
      ><el-button link @click="load">重试</el-button></el-alert
    ><el-skeleton v-if="!loaded && busy" :rows="6" animated /><template
      v-else-if="loaded"
      ><section class="settings-panel">
        <h2>价格待确认</h2>
        <p v-if="pending">
          当前有
          {{
            pending.toLocaleString()
          }}
          条入库记录缺少可用价格，请查看供应商和适用价格。
        </p>
        <p v-else>当前没有待确认价格记录。同步后的价格异常会显示在这里。</p>
        <router-link to="/purchase-in?price_status=待确认"
          >查看待确认记录</router-link
        >
      </section>
      <section class="settings-panel">
        <h2>未读通知</h2>
        <p v-if="!notifications.length">暂无未读通知。</p>
        <ul v-else>
          <li v-for="n in notifications" :key="n.id">{{ n.message }}</li>
        </ul>
        <router-link to="/system/notifications">查看系统通知</router-link>
      </section>
      <section class="table-panel">
        <h2 class="section-title">最近同步</h2>
        <el-table :data="runs"
          ><el-table-column
            prop="begin_at"
            label="同步起点"
            min-width="180"
          /><el-table-column
            prop="end_at"
            label="同步终点"
            min-width="180"
          /><el-table-column label="状态" width="110"
            ><template #default="s">{{
              states[s.row.status] || s.row.status
            }}</template></el-table-column
          ><template #empty
            ><div class="empty-state">
              <strong>暂无同步任务</strong
              ><span>启用同步任务后，执行进度会显示在这里。</span>
            </div></template
          ></el-table
        >
        <p>
          <router-link to="/system/sync-runs">查看全部同步任务</router-link>
        </p>
      </section></template
    >
  </div>
</template>
