import { describe, expect, it } from "vitest";
import { AxiosError, type AxiosResponse } from "axios";
import { messageOf } from "../src/app/api";

describe("API error messages", () => {
  it("shows the business message returned by the server", () => {
    const response = {
      data: { message: "记录已被其他操作更新" },
      status: 409,
      statusText: "Conflict",
      headers: {},
      config: {},
    } as AxiosResponse;
    const error = new AxiosError(
      "Request failed",
      undefined,
      undefined,
      undefined,
      response,
    );
    expect(messageOf(error)).toBe("记录已被其他操作更新");
  });

  it("uses a safe retry message when a request has no server response", () => {
    expect(messageOf(new AxiosError("Network Error"))).toBe(
      "请求未完成，请稍后重试",
    );
  });

  it("preserves a useful local validation message", () => {
    expect(messageOf(new Error("请输入用户名和密码"))).toBe(
      "请输入用户名和密码",
    );
  });
});
