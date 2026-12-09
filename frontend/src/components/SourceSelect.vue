<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { api } from "../app/api";
const props = defineProps<{
    modelValue?: string;
    kind: "style_code" | "properties_value";
    styleCode?: string;
    disabled?: boolean;
  }>(),
  emit = defineEmits(["update:modelValue"]);
const options = ref<string[]>([]),
  busy = ref(false),
  error = ref("");
async function search(q = "") {
  if (props.kind === "properties_value" && !props.styleCode) {
    options.value = [];
    error.value = "";
    return;
  }
  busy.value = true;
  error.value = "";
  try {
    options.value = (
      await api.get("/source-options", {
        params: { kind: props.kind, style_code: props.styleCode || "", q },
      })
    ).data.items;
  } catch {
    error.value = "选项加载失败，点击重试";
  } finally {
    busy.value = false;
  }
}
watch(
  () => props.styleCode,
  () => search(),
);
onMounted(() => search());
</script>
<template>
  <div class="reference-control">
    <el-select
      :model-value="modelValue"
      @update:model-value="(v: string) => emit('update:modelValue', v)"
      remote
      filterable
      :remote-method="search"
      :loading="busy"
      :disabled="disabled"
      :placeholder="
        kind === 'style_code' ? '选择聚水潭款式编号' : '选择颜色及规格'
      "
      @visible-change="(v: boolean) => v && search()"
      ><el-option
        v-for="value in options"
        :key="value"
        :label="value"
        :value="value" /><el-option
        v-if="modelValue && !options.includes(modelValue)"
        :label="modelValue"
        :value="modelValue" /></el-select
    ><button v-if="error" class="text-error" type="button" @click="search()">
      {{ error }}
    </button>
  </div>
</template>
