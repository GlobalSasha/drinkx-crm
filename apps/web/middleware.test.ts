// @vitest-environment node
import { NextRequest, NextResponse } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const updateSession = vi.fn();
vi.mock("@/lib/supabase/middleware", () => ({
  updateSession: (req: NextRequest) => updateSession(req),
}));
vi.mock("@/lib/dev-auth", () => ({
  devAuthBypassEnabled: () => false,
  DEV_STUB_USER: { id: "x", email: "x" },
}));

import { middleware } from "./middleware";

function req(path: string) {
  return new NextRequest(new URL(path, "https://crm.drinkx.tech"));
}

beforeEach(() => {
  updateSession.mockReset();
  updateSession.mockImplementation(async (request: NextRequest) => ({
    response: NextResponse.next({ request }),
    user: null,
  }));
});

describe("middleware — статические файлы (план 037, BUG-58)", () => {
  it.each(["/sw.js", "/manifest.webmanifest", "/icons/icon-192.png"])(
    "%s отдаётся без обращения к Supabase Auth",
    async (path) => {
      const res = await middleware(req(path));
      expect(updateSession).not.toHaveBeenCalled();
      expect(res.headers.get("Location")).toBeNull();
    },
  );

  it("страница без входа по-прежнему уводит на /sign-in", async () => {
    const res = await middleware(req("/today"));
    expect(updateSession).toHaveBeenCalledTimes(1);
    expect(res.headers.get("Location")).toBe("https://crm.drinkx.tech/sign-in?next=%2Ftoday");
  });
});
