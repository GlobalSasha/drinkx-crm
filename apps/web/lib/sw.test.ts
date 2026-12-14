// @vitest-environment node
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// sw.js — обычный скрипт без экспортов, поэтому выполняем его с подставным
// `self` и достаём функцию выбора адреса.
function loadNotificationTarget(): (path: unknown, origin: string) => string {
  const source = readFileSync(path.join(__dirname, "../public/sw.js"), "utf8");
  const self = { addEventListener: () => {}, location: { origin: ORIGIN } };
  return new Function("self", `${source}\nreturn notificationTarget;`)(self);
}

const ORIGIN = "https://crm.drinkx.tech";

describe("sw.js — куда ведёт тап по уведомлению (план 028, BUG-06)", () => {
  const target = loadNotificationTarget();

  it("страница CRM открывается как есть", () => {
    expect(target("/leads/42", ORIGIN)).toBe(`${ORIGIN}/leads/42`);
    expect(target(`${ORIGIN}/tasks?mine=1`, ORIGIN)).toBe(`${ORIGIN}/tasks?mine=1`);
  });

  it.each([
    "https://evil.example",
    "https://evil.example/leads/42",
    "//evil.example",
    "/\\evil.example",
    "javascript:alert(1)",
    "http://crm.drinkx.tech/today",
  ])("чужой адрес %s заменяется на /today", (url) => {
    expect(target(url, ORIGIN)).toBe(`${ORIGIN}/today`);
  });

  it("мусор вместо адреса не роняет обработчик", () => {
    expect(target("http://", ORIGIN)).toBe(`${ORIGIN}/today`);
    expect(target({ toString: () => "https://evil.example" }, ORIGIN)).toBe(`${ORIGIN}/today`);
  });
});
