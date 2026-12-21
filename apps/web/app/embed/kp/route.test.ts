// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const getSession = vi.fn();
vi.mock("@/lib/supabase/server", () => ({
  getSupabaseServerClient: async () => ({ auth: { getSession } }),
}));

import { GET } from "./route";

const fetchMock = vi.fn();

function signedIn() {
  getSession.mockResolvedValue({ data: { session: { access_token: "jwt-123" } } });
}

beforeEach(() => {
  getSession.mockReset();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("INTERNAL_API_URL", "http://api.test:8000");
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("GET /kp — доступ (план 028, BUG-02)", () => {
  it("без сессии отправляет на вход и не трогает API", async () => {
    getSession.mockResolvedValue({ data: { session: null } });
    const res = await GET();
    expect(res.status).toBe(307);
    expect(res.headers.get("Location")).toBe("/sign-in?next=%2Fkp");
    expect(fetchMock).not.toHaveBeenCalled();
    expect(await res.text()).not.toContain("DrinkX КП");
  });

  it.each([401, 403])("не отдаёт файл, когда /auth/me отвечает %i", async (status) => {
    signedIn();
    fetchMock.mockResolvedValue(new Response("{}", { status }));
    const res = await GET();
    expect(res.status).toBe(403);
    expect(res.headers.get("Cache-Control")).toBe("no-store");
    expect(await res.text()).not.toContain("DrinkX КП");
  });

  it("закрыт, когда API недоступен", async () => {
    signedIn();
    fetchMock.mockRejectedValue(new TypeError("fetch failed"));
    const res = await GET();
    expect(res.status).toBe(503);
    expect(await res.text()).not.toContain("DrinkX КП");
  });

  it("спрашивает /auth/me с токеном сессии", async () => {
    signedIn();
    fetchMock.mockResolvedValue(new Response("{}", { status: 200 }));
    await GET();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://api.test:8000/auth/me");
    expect(init.headers.Authorization).toBe("Bearer jwt-123");
    expect(init.cache).toBe("no-store");
  });

  it("если первый адрес API не ответил, пробует следующий", async () => {
    vi.stubEnv("INTERNAL_API_URL", "");
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("NEXT_PUBLIC_API_URL", "https://crm.test/api");
    signedIn();
    fetchMock
      .mockRejectedValueOnce(new TypeError("getaddrinfo ENOTFOUND api"))
      .mockResolvedValueOnce(new Response("{}", { status: 200 }));
    const res = await GET();
    expect(res.status).toBe(200);
    expect(fetchMock.mock.calls.map((c) => c[0])).toEqual([
      "http://api:8000/auth/me",
      "https://crm.test/api/auth/me",
    ]);
  });

  it("отказ первого адреса окончателен — второй не спрашиваем", async () => {
    vi.stubEnv("INTERNAL_API_URL", "");
    vi.stubEnv("NODE_ENV", "production");
    signedIn();
    fetchMock.mockResolvedValue(new Response("{}", { status: 403 }));
    const res = await GET();
    expect(res.status).toBe(403);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("GET /kp — файл", () => {
  beforeEach(() => {
    signedIn();
    fetchMock.mockResolvedValue(new Response("{}", { status: 200 }));
  });

  it("отдаёт конфигуратор как HTML и запрещает кэшировать", async () => {
    const res = await GET();
    expect(res.status).toBe(200);
    expect(res.headers.get("Content-Type")).toBe("text/html; charset=utf-8");
    expect(res.headers.get("Cache-Control")).toBe("no-store");
    expect(await res.text()).toContain("<title>DrinkX КП</title>");
  });

  // Сборщик конфигуратора однажды обрезал скрипт на середине: страница
  // открывалась, но расчёт был пуст. Ловим такой файл при замене kp.html.
  it("файл цел: скрипты закрыты и разбираются", async () => {
    const html = await (await GET()).text();
    const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)];
    expect(scripts.length).toBe(html.split("<script").length - 1);
    expect(scripts.length).toBeGreaterThan(0);
    for (const [, code] of scripts) {
      expect(() => new Function(code)).not.toThrow();
    }
    expect(html.trimEnd().endsWith("</html>")).toBe(true);
  });
});
