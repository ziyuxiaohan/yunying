import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { api, setCsrf } from "./api";
export interface User {
  id: string;
  username: string;
  display_name: string;
  role: string;
  version: number;
}
export const useAuth = defineStore("auth", () => {
  const user = ref<User | null>(null);
  const manager = computed(() => !!user.value && user.value.role !== "finance");
  async function restore() {
    const { data } = await api.get("/auth/me");
    user.value = data.user;
    setCsrf(data.csrf_token);
  }
  async function login(username: string, password: string) {
    const { data } = await api.post("/auth/login", { username, password });
    user.value = data.user;
    setCsrf(data.csrf_token);
  }
  async function logout() {
    await api.post("/auth/logout");
    clear();
  }
  function clear() {
    user.value = null;
    setCsrf("");
  }
  return { user, manager, restore, login, logout, clear };
});
