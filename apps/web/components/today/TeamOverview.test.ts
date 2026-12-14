import { describe, expect, it } from "vitest";

import { alertText, lastActiveTone } from "./TeamOverview";

describe("alertText", () => {
  it("ни разу не входил — без «0 дней»", () => {
    expect(alertText({ type: "silent", user_id: "u", name: "Аркадий", days: null })).toBe(
      "Аркадий ещё ни разу не заходил",
    );
  });

  it("не заходил N дней и застрявшие лиды — со склонением", () => {
    expect(alertText({ type: "silent", user_id: "u", name: "Кирилл", days: 3 })).toBe(
      "Кирилл не заходил 3 дня",
    );
    expect(alertText({ type: "stuck", user_id: "u", name: "Дмитрий", count: 5 })).toBe(
      "Дмитрий: 5 лидов стоят без движения 7+ дней",
    );
  });
});

describe("lastActiveTone", () => {
  const now = Date.parse("2026-12-13T12:00:00Z");
  const ago = (h: number) => new Date(now - h * 3600_000).toISOString();

  it("зелёный — за сутки, обычный — до двух, красный — дольше или никогда", () => {
    expect(lastActiveTone(ago(2), now)).toBe("text-success");
    expect(lastActiveTone(ago(30), now)).toBe("text-brand-muted-strong");
    expect(lastActiveTone(ago(120), now)).toBe("text-rose");
    expect(lastActiveTone(null, now)).toBe("text-rose");
  });
});
