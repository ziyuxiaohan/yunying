import axios from "axios";

export const api = axios.create({ baseURL: "/api/v1", withCredentials: true });
let csrf = "";
type CryptoUuidSource = Pick<Crypto, "getRandomValues"> &
  Partial<Pick<Crypto, "randomUUID">>;

export function createUuid(source: CryptoUuidSource = crypto) {
  if (typeof source.randomUUID === "function")
    return source.randomUUID.call(source);

  // randomUUID is restricted to secure contexts in browsers. getRandomValues
  // remains available over HTTP and provides cryptographically strong bytes.
  const bytes = source.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6]! & 0x0f) | 0x40;
  bytes[8] = (bytes[8]! & 0x3f) | 0x80;
  const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, "0"));
  return [
    hex.slice(0, 4).join(""),
    hex.slice(4, 6).join(""),
    hex.slice(6, 8).join(""),
    hex.slice(8, 10).join(""),
    hex.slice(10, 16).join(""),
  ].join("-");
}

export function setCsrf(value: string) {
  csrf = value;
}
api.interceptors.request.use((config) => {
  if (config.method && !["get", "head"].includes(config.method)) {
    config.headers["X-CSRF-Token"] = csrf;
    config.headers["Idempotency-Key"] ??= createUuid();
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
