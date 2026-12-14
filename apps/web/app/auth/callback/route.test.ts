// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";

const exchangeCodeForSession = vi.fn();
vi.mock("@/lib/supabase/server", () => ({
  getSupabaseServerClient: async () => ({ auth: { exchangeCodeForSession } }),
}));

import { GET } from "./route";

function request(path: string, headers: Record<string, string>) {
  return new NextRequest(`http://0.0.0.0:3000${path}`, { headers });
}

beforeEach(() => {
  exchangeCodeForSession.mockReset();
  exchangeCodeForSession.mockResolvedValue({ error: null });
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("GET /auth/callback — адрес возврата (план 028, BUG-06)", () => {
  it("подменённый пересылаемый хост не влияет на редирект", async () => {
    const res = await GET(
      request("/auth/callback?code=abc&next=/pipeline", {
        host: "crm.drinkx.tech",
        "x-forwarded-host": "evil.example",
        "x-forwarded-proto": "https",
      }),
    );
    expect(res.headers.get("location")).toBe("https://crm.drinkx.tech/pipeline");
  });

  it("и при неудачном входе тоже", async () => {
    exchangeCodeForSession.mockResolvedValue({ error: new Error("bad code") });
    const res = await GET(
      request("/auth/callback?code=abc", {
        host: "crm.drinkx.tech",
        "x-forwarded-host": "evil.example",
        "x-forwarded-proto": "https",
      }),
    );
    expect(res.headers.get("location")).toBe(
      "https://crm.drinkx.tech/sign-in?error=auth_callback_failed",
    );
  });

  it("Host с посторонними символами не становится базой редиректа", async () => {
    const res = await GET(
      request("/auth/callback?code=abc", {
        host: "evil.example/@crm.drinkx.tech",
        "x-forwarded-proto": "https",
      }),
    );
    expect(new URL(res.headers.get("location")!).host).toBe("0.0.0.0:3000");
  });

  it("протокол принимается только http или https", async () => {
    const res = await GET(
      request("/auth/callback?code=abc", {
        host: "crm.drinkx.tech",
        "x-forwarded-proto": "javascript",
      }),
    );
    expect(res.headers.get("location")).toBe("http://crm.drinkx.tech/today");
  });

  it("заданный адрес приложения важнее заголовков", async () => {
    vi.stubEnv("NEXT_PUBLIC_APP_URL", "https://crm.drinkx.tech");
    const res = await GET(
      request("/auth/callback?code=abc&next=/today", {
        host: "other.example",
        "x-forwarded-proto": "http",
      }),
    );
    expect(res.headers.get("location")).toBe("https://crm.drinkx.tech/today");
  });

  it("внешний next по-прежнему отбрасывается", async () => {
    const res = await GET(
      request("/auth/callback?code=abc&next=https://evil.example/x", {
        host: "crm.drinkx.tech",
        "x-forwarded-proto": "https",
      }),
    );
    expect(res.headers.get("location")).toBe("https://crm.drinkx.tech/today");
  });
});
