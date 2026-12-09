import { ref, watch, onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";
import { api, messageOf } from "../app/api";
export function useList(
  resource: () => string,
  defaultFilters: Record<string, string> = {},
) {
  const route = useRoute(),
    router = useRouter(),
    rows = ref<any[]>([]),
    total = ref(0),
    busy = ref(false),
    loaded = ref(false),
    error = ref("");
  const filters = ref<Record<string, string>>({ ...defaultFilters });
  const page = ref(1);
  function hydrate() {
    for (const k of Object.keys(defaultFilters))
      filters.value[k] = String(route.query[k] || "");
    page.value = Math.max(1, Number(route.query.page) || 1);
  }
  let sequence = 0;
  async function load() {
    const seq = ++sequence;
    busy.value = true;
    error.value = "";
    try {
      const { data } = await api.get("/" + resource(), {
        params: { ...filters.value, page: page.value, page_size: 20 },
      });
      if (seq !== sequence) return;
      rows.value = data.items;
      total.value = data.total;
      loaded.value = true;
    } catch (e) {
      if (seq === sequence) error.value = messageOf(e);
    } finally {
      if (seq === sequence) busy.value = false;
    }
  }
  async function search(resetPage = true) {
    if (resetPage) page.value = 1;
    const query = Object.fromEntries(
      Object.entries({ ...filters.value, page: String(page.value) }).filter(
        ([, v]) => v,
      ),
    );
    if (router.resolve({ query }).fullPath === route.fullPath) await load();
    else await router.replace({ query });
  }
  function reset() {
    filters.value = { ...defaultFilters };
    return search();
  }
  watch(
    () => route.fullPath,
    () => {
      hydrate();
      load();
    },
  );
  onMounted(() => {
    hydrate();
    load();
  });
  return {
    rows,
    total,
    busy,
    loaded,
    error,
    filters,
    page,
    load,
    search,
    reset,
  };
}
