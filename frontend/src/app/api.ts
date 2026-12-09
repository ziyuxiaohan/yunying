import axios from "axios";

export const api = axios.create({ baseURL: "/api/v1", withCredentials: true });
let csrf = "";
export function setCsrf(value: string) {
  csrf = value;
}
api.interceptors.request.use((config) => {
  if (config.method && !["get", "head"].includes(config.method)) {
    config.headers["X-CSRF-Token"] = csrf;
    config.headers["Idempotency-Key"] ??= crypto.randomUUID();
  }
  return config;
});
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (
      error.response?.status === 401 &&
      !["/auth/login", "/auth/me"].includes(error.config?.url)
    ) {
      window.dispatchEvent(new Event("linlin-unauthorized"));
    }
    return Promise.reject(error);
  },
);
export function messageOf(error: unknown): string {
  if (axios.isAxiosError(error))
    return error.response?.data?.message || "请求未完成，请稍后重试";
  return error instanceof Error ? error.message : "请求未完成，请稍后重试";
}
