// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const getSession = vi.fn();
vi.mock("@/lib/supabase/server", () => ({
  getSupabaseServerClient: async () => ({ auth: { getSession } }),
}));

import { GET } from "./route";

const fetchMock = vi.fn();
const TITLE = "<title>Дилерская матрица AeroMilk</title>";

function signedIn() {
  getSession.mockResolvedValue({ data: { session: { access_token: "jwt-123" } } });
}
const me = (role: string) => new Response(JSON.stringify({ role }), { status: 200 });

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

describe("GET /dealer-matrix — доступ только руководству", () => {
  it("без сессии отправляет на вход с возвратом и не трогает API", async () => {
    getSession.mockResolvedValue({ data: { session: null } });
    const res = await GET();
    expect(res.status).toBe(307);
    expect(res.headers.get("Location")).toBe("/sign-in?next=%2Fdealer-matrix");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it.each(["admin", "head"])("роль %s видит матрицу", async (role) => {
    signedIn();
    fetchMock.mockResolvedValue(me(role));
    const res = await GET();
    expect(res.status).toBe(200);
    expect(res.headers.get("Content-Type")).toBe("text/html; charset=utf-8");
    expect(res.headers.get("Cache-Control")).toBe("no-store");
    expect(await res.text()).toContain(TITLE);
  });

  it.each(["manager", "", "superuser"])("роль «%s» — 403, файл не отдаём", async (role) => {
    signedIn();
    fetchMock.mockResolvedValue(me(role));
    const res = await GET();
    expect(res.status).toBe(403);
    expect(await res.text()).not.toContain(TITLE);
  });

  it("ответ /auth/me без роли или не JSON — 403", async () => {
    signedIn();
    fetchMock.mockResolvedValueOnce(new Response("{}", { status: 200 }));
    expect((await GET()).status).toBe(403);
    fetchMock.mockResolvedValueOnce(new Response("not json", { status: 200 }));
    expect((await GET()).status).toBe(403);
  });

  it.each([401, 403])("не приглашён (/auth/me → %i) — 403", async (status) => {
    signedIn();
    fetchMock.mockResolvedValue(new Response("{}", { status }));
    const res = await GET();
    expect(res.status).toBe(403);
    expect(await res.text()).not.toContain(TITLE);
  });

  it("закрыт, когда API недоступен", async () => {
    signedIn();
    fetchMock.mockRejectedValue(new TypeError("fetch failed"));
    const res = await GET();
    expect(res.status).toBe(503);
    expect(await res.text()).not.toContain(TITLE);
  });
});

describe("GET /dealer-matrix — файл", () => {
  it("файл цел: скрипты закрыты и разбираются", async () => {
    signedIn();
    fetchMock.mockResolvedValue(me("admin"));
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
