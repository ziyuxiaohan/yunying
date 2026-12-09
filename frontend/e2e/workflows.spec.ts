import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync } from "node:fs";
const credentials = JSON.parse(
  readFileSync(
    new URL("../../.secrets/application/initial-admin.json", import.meta.url),
    "utf8",
  ),
);

test("login, deep link, filtering, entry form and master navigation", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/purchase-in?price_status=待确认");
  await expect(page.getByRole("heading", { name: "欢迎回来" })).toBeVisible();
  await page
    .getByRole("textbox", { name: "用户名", exact: true })
    .fill(credentials.username);
  await page
    .getByRole("textbox", { name: "密码", exact: true })
    .fill(credentials.password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "采购入库", exact: true }),
  ).toBeVisible();
  await expect(page).toHaveURL(/price_status=/);
  await page
    .getByRole("textbox", { name: "搜索单号、款式、商品", exact: true })
    .fill("E2E_NO_MATCH_SYNTHETIC");
  await page.getByRole("button", { name: "查询", exact: true }).click();
  await expect(
    page.getByText("没有符合条件的记录", { exact: true }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.getByRole("textbox", { name: "搜索单号、款式、商品", exact: true }),
  ).toHaveValue("E2E_NO_MATCH_SYNTHETIC");
  await page.getByRole("link", { name: "记账管理", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "记账管理", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "新增流水", exact: true }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "录入未成功行" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "关闭此对话框" }).click();
  await expect(page.getByRole("dialog")).toBeHidden();
  await page.getByRole("link", { name: "供应商", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "供应商", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "新增供应商", exact: true })
    .first()
    .click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: "关闭此对话框" }).click();
  await expect(page.getByRole("dialog")).toBeHidden();
  const accessibility = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  expect(
    accessibility.violations.map((v) => ({
      id: v.id,
      impact: v.impact,
      nodes: v.nodes.map((n) => n.target),
    })),
  ).toEqual([]);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  expect(errors).toEqual([]);
});

test("network error preserves the filter and offers retry", async ({
  page,
}) => {
  await page.goto("/login");
  await page
    .getByRole("textbox", { name: "用户名", exact: true })
    .fill(credentials.username);
  await page
    .getByRole("textbox", { name: "密码", exact: true })
    .fill(credentials.password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "采购入库", exact: true }),
  ).toBeVisible();
  await page.route("**/api/v1/purchase-in?**", (route) => route.abort());
  await page
    .getByRole("textbox", { name: "搜索单号、款式、商品", exact: true })
    .fill("RETRY_TEST");
  await page.getByRole("button", { name: "查询", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "重新加载", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("textbox", { name: "搜索单号、款式、商品", exact: true }),
  ).toHaveValue("RETRY_TEST");
  await page.unroute("**/api/v1/purchase-in?**");
  await page.getByRole("button", { name: "重新加载", exact: true }).click();
  await expect(
    page.getByText("没有符合条件的记录", { exact: true }),
  ).toBeVisible();
});
