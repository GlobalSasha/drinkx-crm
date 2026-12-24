import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { NotificationOut } from "@/lib/types";
import { notificationPath } from "./notification-path";
import { openFileInNewTab } from "./open-file";
import { parseAmount } from "./parse-amount";
import { matchesRotting, parseRottingFilter } from "./rotting";
import { useErrorToast } from "./store/error-toast";

const n = (over: Partial<NotificationOut>) =>
  ({ kind: "system", lead_id: null, project_id: null, ...over }) as NotificationOut;

describe("notificationPath", () => {
  it.each([
    [{ project_id: "p", lead_id: "l" }, "/projects/p"],
    [{ lead_id: "l" }, "/leads/l"],
    [{ kind: "leads_assigned" }, "/pipeline"],
    [{ kind: "leads_assigned", lead_id: "l" }, "/leads/l"],
    [{ kind: "daily_plan_ready" }, null],
  ])("%o → %s", (over, path) => expect(notificationPath(n(over))).toBe(path));
});

describe("parseAmount", () => {
  it.each([
    ["2 400 000", 2400000],
    ["2\u00a0400\u00a0000 ₽", 2400000],
    ["1500,50", 1500.5],
    ["0", 0],
    ["-5", null],
    ["", null],
    ["2 млн", null],
    ["1e5", null],
    ["2.400.000", null],
  ])("«%s» → %s", (text, value) => expect(parseAmount(text)).toBe(value));
});

describe("застрявшие лиды", () => {
  const step = { is_rotting_stage: false, is_rotting_next_step: true };
  it("чужое значение фильтра не отбирает ничего", () => {
    expect(parseRottingFilter("мусор")).toBeNull();
    expect(parseRottingFilter(null)).toBeNull();
  });
  it("/team считает и просроченный шаг, /today — только срок этапа", () => {
    expect(matchesRotting(step, "rotting")).toBe(true);
    expect(matchesRotting(step, "rotting_stage")).toBe(false);
  });
});

describe("openFileInNewTab", () => {
  beforeEach(() => useErrorToast.setState({ message: null }));
  afterEach(() => vi.restoreAllMocks());
  const fakeTab = () => ({ opener: {}, location: { href: "" }, close: vi.fn() });

  it("вкладка открывается до ответа сервера, адрес — после", async () => {
    const tab = fakeTab();
    const open = vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    let answer!: (url: string) => void;
    const done = openFileInNewTab(() => new Promise((r) => (answer = r)));
    expect(open).toHaveBeenCalledOnce();
    expect(tab.location.href).toBe("");
    answer("https://files/x.pdf");
    await done;
    expect(tab.location.href).toBe("https://files/x.pdf");
    expect(tab.opener).toBeNull();
  });

  it("сервер отказал — пустая вкладка закрывается", async () => {
    const tab = fakeTab();
    vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    await openFileInNewTab(() => Promise.reject(new Error("500")));
    expect(tab.close).toHaveBeenCalledOnce();
  });

  it("браузер не дал вкладку — говорим об этом и файл не запрашиваем", async () => {
    vi.spyOn(window, "open").mockReturnValue(null);
    const getUrl = vi.fn();
    await openFileInNewTab(getUrl);
    expect(getUrl).not.toHaveBeenCalled();
    expect(useErrorToast.getState().message).toMatch(/всплывающие окна/);
  });
});
