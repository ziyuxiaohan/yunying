<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { api } from "../app/api";
const props = defineProps<{
  modelValue?: string | null;
  resource: string;
  label?: string;
  filters?: Record<string, string>;
  disabled?: boolean;
  required?: boolean;
}>();
const emit = defineEmits(["update:modelValue"]);
const options = ref<any[]>([]),
  busy = ref(false),
  error = ref("");
let sequence = 0;
async function search(q = "") {
  const seq = ++sequence;
  busy.value = true;
  error.value = "";
  try {
    const { data } = await api.get("/" + props.resource, {
      params: { q, active: "true", page_size: 50, ...props.filters },
    });
    if (seq !== sequence) return;
    options.value = data.items;
    if (
      props.modelValue &&
      !options.value.some((o) => o.id === props.modelValue)
    ) {
      const { data: item } = await api.get(
        `/${props.resource}/${props.modelValue}`,
      );
      options.value.unshift(item);
    }
  } catch {
    error.value = "选项加载失败，点击重试";
  } finally {
    if (seq === sequence) busy.value = false;
  }
}
watch(
  () => [props.resource, JSON.stringify(props.filters), props.modelValue],
  () => search(),
);
onMounted(() => search());
</script>
<template>
  <div class="reference-control">
    <el-select
      :model-value="modelValue"
      @update:model-value="(v: string) => emit('update:modelValue', v)"
      filterable
      remote
      :remote-method="search"
      :loading="busy"
      :placeholder="label || '请选择'"
      :disabled="disabled"
      :clearable="!required"
      :aria-label="label"
      @visible-change="(v: boolean) => v && search()"
      ><el-option
        v-for="o in options"
        :key="o.id"
        :label="o.short_name || o.name || o.username"
        :value="o.id" /></el-select
    ><button v-if="error" type="button" class="text-error" @click="search()">
      {{ error }}
    </button>
  </div>
</template>
