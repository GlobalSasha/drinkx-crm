import { describe, expect, it } from "vitest";
import type { DuplicateLeadBrief, DuplicatePair } from "@/lib/types";
import { clientGroupCount, duplicateMarks, pairsInView } from "./duplicate-marks";

function lead(id: string, owner: string | null = "me"): DuplicateLeadBrief {
  return {
    id, company_name: `Лид ${id}`, assigned_to: owner, owner_name: null,
    stage_id: null, stage_name: null, pipeline_id: null, city: null,
    website: null, phone: null, inn: null, created_at: null,
    open_tasks_count: 0, comments_count: 0,
  };
}

function pair(a: DuplicateLeadBrief, b: DuplicateLeadBrief, strong = false): DuplicatePair {
  return { a, b, strong, reasons: strong ? ["site"] : ["name"] };
}

describe("duplicateMarks", () => {
  it("помечает копию в общей базе сильнее всего", () => {
    const mine = lead("1");
    const marks = duplicateMarks(
      [pair(mine, lead("2"), true), pair(mine, lead("3", null))],
      new Set(["1", "2"]),
    );
    expect(marks.get("1")?.kind).toBe("pool");
    expect(marks.get("1")?.partners).toEqual(["Лид 2", "Лид 3"]);
    expect(marks.get("2")?.kind).toBe("strong");
    expect(marks.has("3")).toBe(false); // лида из базы нет на доске
  });

  it("совпадение только по названию — слабая метка", () => {
    const marks = duplicateMarks([pair(lead("1"), lead("2"))], new Set(["1", "2"]));
    expect(marks.get("1")?.kind).toBe("name");
  });
});

describe("pairsInView / clientGroupCount", () => {
  it("считает клиентов, а не пары", () => {
    const [a, b, c, d, e] = ["a", "b", "c", "d", "e"].map((id) => lead(id));
    const pairs = [pair(a, b), pair(b, c), pair(a, c), pair(d, e)];
    expect(clientGroupCount(pairs)).toBe(2);
    expect(pairsInView(pairs, new Set(["e"]))).toHaveLength(1);
  });
});
