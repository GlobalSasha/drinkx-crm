import { afterEach, describe, expect, it, vi } from "vitest";

// BUG-50: страница ошибки nginx (413/502) вместо JSON роняла загрузку с
// SyntaxError, и человек видел «Не удалось загрузить файл» без причины.

vi.mock("@/lib/supabase/browser", () => ({
  getSupabaseBrowserClient: () => ({
    auth: { getSession: async () => ({ data: { session: null } }) },
  }),
}));

import { ApiError } from "@/lib/api-client";
import { uploadImport } from "./use-import";

function respond(status: number, text: string) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: status < 400, status, text: async () => text })),
  );
}

describe("uploadImport", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("413 со страницей nginx — понятная ApiError, а не SyntaxError", async () => {
    respond(413, "<html><body>413 Request Entity Too Large</body></html>");
    const err = await uploadImport(new File(["a"], "x.csv")).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(413);
    expect(err.body.detail).toBe("Файл слишком большой для сервера.");
  });

  it("502 со страницей nginx — ApiError с номером ошибки", async () => {
    respond(502, "<html>Bad Gateway</html>");
    const err = await uploadImport(new File(["a"], "x.csv")).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.body.detail).toContain("502");
  });

  it("обычный JSON-ответ разбирается как раньше", async () => {
    respond(200, JSON.stringify({ id: "job-1", status: "uploaded" }));
    await expect(uploadImport(new File(["a"], "x.csv"))).resolves.toMatchObject({ id: "job-1" });
  });
});
