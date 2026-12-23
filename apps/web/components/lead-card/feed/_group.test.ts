import { describe, expect, it } from "vitest";
import type { FeedItemOut } from "@/lib/types";
import { groupFeed } from "./_group";

function it_(id: string, type: string, at: string, payload: Record<string, unknown> = {}): FeedItemOut {
  return { id, type, created_at: at, payload_json: payload } as unknown as FeedItemOut;
}

describe("groupFeed", () => {
  it("сворачивает три служебных события подряд в одну серию", () => {
    const out = groupFeed([
      it_("a", "system", "2026-12-09T10:03:00Z"),
      it_("b", "enrichment_done", "2026-12-09T10:02:00Z"),
      it_("c", "system", "2026-12-09T10:01:00Z"),
      it_("d", "comment", "2026-12-09T10:00:00Z"),
    ]);
    expect(out.map((e) => e.kind)).toEqual(["run", "item"]);
    expect(out[0]).toMatchObject({ key: "a" });
  });

  it("два подряд не сворачивает", () => {
    const out = groupFeed([
      it_("a", "system", "2026-12-09T10:03:00Z"),
      it_("b", "system", "2026-12-09T10:02:00Z"),
      it_("c", "comment", "2026-12-09T10:01:00Z"),
    ]);
    expect(out.map((e) => e.kind)).toEqual(["item", "item", "item"]);
  });

  it("смена стадии и передача лида всегда на виду и разрывают серию", () => {
    const out = groupFeed([
      it_("a", "system", "2026-12-09T10:05:00Z"),
      it_("b", "system", "2026-12-09T10:04:00Z"),
      it_("c", "stage_change", "2026-12-09T10:03:00Z"),
      it_("d", "lead_assigned", "2026-12-09T10:02:00Z", { source: "transfer" }),
      it_("e", "system", "2026-12-09T10:01:00Z"),
    ]);
    expect(out.every((e) => e.kind === "item")).toBe(true);
  });

  it("события проекта всегда на виду", () => {
    const at = "2026-12-09T10:00:00Z";
    const project = (id: string) => it_(id, "system", at, { source: "project", event: "created" });
    const out = groupFeed([project("a"), project("b"), project("c")]);
    expect(out.every((e) => e.kind === "item")).toBe(true);
  });

  it("серия не переходит через границу дня", () => {
    const out = groupFeed([
      it_("a", "system", "2026-12-10T10:00:00Z"),
      it_("b", "system", "2026-12-10T09:00:00Z"),
      it_("c", "system", "2026-12-08T10:00:00Z"),
      it_("d", "system", "2026-12-08T09:00:00Z"),
    ]);
    expect(out.map((e) => e.kind)).toEqual(["item", "item", "item", "item"]);
  });
});
