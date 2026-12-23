import { describe, expect, it } from "vitest";
import type { ProjectBrief, ProjectStep } from "@/lib/types";
import { datePercent, overviewRow, projectRows, timelineRange } from "./project-timeline";

const TODAY = "2026-04-20";
// 91 день: удобно считать проценты.
const RANGE = { from: "2026-02-01", to: "2026-05-02" };
const pct = (days: number) => (days / 91) * 100;

function project(patch: Partial<ProjectBrief> = {}): ProjectBrief {
  return {
    id: "p1",
    lead_id: "l1",
    company_name: "Ромашка",
    manager_id: null,
    manager_name: null,
    name: "Пилот · Ромашка",
    status: "running",
    day: 44,
    planned_start: null,
    started_on: "2026-03-08",
    finished_at: null,
    created_at: "2026-02-02T09:00:00Z",
    overdue_steps: 0,
    next_step: null,
    problems: [],
    no_dates: false,
    steps: [],
    ...patch,
  };
}

function step(patch: Partial<ProjectStep> = {}): ProjectStep {
  return {
    id: "s1",
    name: "Документы",
    starts_on: null,
    ends_on: null,
    responsible: null,
    done: false,
    overdue: false,
    ...patch,
  };
}

const preparing = (patch: Partial<ProjectBrief> = {}) =>
  project({ status: "preparation", day: null, started_on: null, ...patch });

const head = (p: ProjectBrief) => projectRows(p, RANGE, TODAY)[0];
const bar = (p: ProjectBrief, kind: "prep" | "pilot") => head(p).bars.find((b) => b.kind === kind);
const stepRow = (s: ProjectStep, p = project()) =>
  projectRows({ ...p, steps: [s] }, RANGE, TODAY)[1];

describe("pilot and preparation bars", () => {
  it("pilot bar ends today", () => {
    const pilot = bar(project(), "pilot")!;
    expect(pilot.left).toBeCloseTo(pct(35));
    expect(pilot.width).toBeCloseTo(pct(44));
    expect(pilot.left + pilot.width).toBeCloseTo(datePercent(RANGE, TODAY, "end"));
    expect(pilot.state).toBe("active");
  });

  it("finished pilot ends on the Moscow finish date", () => {
    // 21:30 UTC 31 марта — уже 1 апреля по Москве.
    const pilot = bar(project({ status: "won", finished_at: "2026-03-31T21:30:00Z" }), "pilot")!;
    expect(pilot.left + pilot.width).toBeCloseTo(datePercent(RANGE, "2026-04-01", "end"));
    expect(pilot.state).toBe("done");
  });

  it("preparation runs from creation up to the launch", () => {
    const prep = bar(project(), "prep")!;
    expect(prep.left).toBeCloseTo(pct(1));
    expect(prep.left + prep.width).toBeCloseTo(pct(35));
    expect(prep.state).toBe("done");
  });

  it("past launch has no prep bar", () => {
    expect(bar(project({ started_on: "2026-02-01" }), "prep")).toBeUndefined();
  });

  it("preparation runs to the planned date when it is ahead, to today when it has passed", () => {
    const ahead = bar(preparing({ planned_start: "2026-04-28" }), "prep")!;
    expect(ahead.left + ahead.width).toBeCloseTo(datePercent(RANGE, "2026-04-28", "end"));
    const passed = bar(preparing({ planned_start: "2026-04-10" }), "prep")!;
    expect(passed.left + passed.width).toBeCloseTo(datePercent(RANGE, TODAY, "end"));
  });

  it("no planned date shows note", () => {
    expect(head(preparing()).note).toBe("Дата запуска не указана");
    expect(overviewRow(preparing(), RANGE, TODAY).note).toBe("Дата запуска не указана");
    expect(head(preparing({ planned_start: "2026-04-28" })).note).toBeUndefined();
    expect(head(project()).note).toBeUndefined();
  });

  it("a project finished without a launch stops at its finish date", () => {
    const p = preparing({ status: "lost", finished_at: "2026-03-01T09:00:00Z", planned_start: "2026-04-28" });
    const prep = bar(p, "prep")!;
    expect(prep.left + prep.width).toBeCloseTo(datePercent(RANGE, "2026-03-01", "end"));
    expect(head(p).note).toBeUndefined();
    expect(head(p).plannedAt).toBeUndefined();
  });

  it("planned launch marker is only for projects in preparation", () => {
    const planned = { planned_start: "2026-04-28" };
    expect(head(preparing(planned)).plannedAt).toBeCloseTo(datePercent(RANGE, "2026-04-28"));
    expect(head(project(planned)).plannedAt).toBeUndefined();
  });
});

describe("step rows", () => {
  it("undated step has no bar", () => {
    expect(stepRow(step())).toMatchObject({ label: "Документы", bars: [], note: "Укажите срок" });
  });

  it.each([{ starts_on: "2026-03-01" }, { ends_on: "2026-03-01" }])("one date is one day: %o", (d) => {
    const [b] = stepRow(step(d)).bars;
    expect(b.left).toBeCloseTo(pct(28));
    expect(b.width).toBeCloseTo(pct(1));
  });

  it.each([
    ["overdue", { ends_on: "2026-04-19" }],
    ["active", { starts_on: "2026-04-01", ends_on: TODAY }],
    ["done", { ends_on: "2026-04-01", done: true }],
    ["future", { starts_on: "2026-04-21" }],
    ["active", { starts_on: "2026-04-01" }],
  ] as const)("step state: %s", (state, patch) => {
    expect(stepRow(step(patch)).bars[0].state).toBe(state);
  });

  it("overdue step says so in words", () => {
    expect(stepRow(step({ ends_on: "2026-04-19" })).note).toBe("Просрочен");
  });

  it("a finished project has no overdue steps", () => {
    const won = project({ status: "won", finished_at: "2026-04-10T09:00:00Z" });
    const row = stepRow(step({ ends_on: "2026-04-01" }), won);
    expect(row.bars[0].state).toBe("unfinished");
    expect(row.note).toBeUndefined();
    expect(row.description).toBe("Документы: 1 апреля 2026, не завершён.");
    expect(overviewRow({ ...won, steps: [step({ ends_on: "2026-04-01" })] }, RANGE, TODAY).note).toBeUndefined();
  });

  it("asks for a date only where it is still needed", () => {
    const won = project({ status: "won", finished_at: "2026-04-10T09:00:00Z" });
    expect(stepRow(step(), won).note).toBe("Без срока");
    expect(stepRow(step({ done: true })).note).toBe("Без срока");
  });

  it("keeps the server order", () => {
    const steps = [step({ id: "b", name: "Меню" }), step({ id: "a", name: "Локации" })];
    expect(projectRows(project({ steps }), RANGE, TODAY).map((r) => r.id)).toEqual(["p1", "b", "a"]);
  });
});

it("overview is one row with preparation, pilot and dated steps", () => {
  const steps = [step({ ends_on: "2026-03-01", done: true }), step({ id: "s2" })];
  const row = overviewRow(project({ steps }), RANGE, TODAY);
  expect(row.label).toBe("Ромашка");
  expect(row.bars.map((b) => b.kind)).toEqual(["prep", "pilot", "step"]);
});

it("overview names overdue steps in words, next to a missing launch date", () => {
  const late = step({ ends_on: "2026-04-19" });
  const note = (p: ProjectBrief) => overviewRow(p, RANGE, TODAY).note;
  expect(note(project({ steps: [late] }))).toBe("Просрочен этап");
  expect(note(project({ steps: [late, { ...late, id: "s2" }] }))).toBe("Просрочено 2 этапа");
  expect(note(preparing({ steps: [late] }))).toBe("Просрочен этап · Дата запуска не указана");
  expect(note(project({ steps: [step({ ends_on: TODAY })] }))).toBeUndefined();
});

it("describes every row in words: what, from, to, state", () => {
  expect(head(project()).description).toBe(
    "Подготовка: 2 февраля 2026 — 7 марта 2026, завершена. Пилот: 8 марта 2026 — 20 апреля 2026, идёт.",
  );
  expect(head(preparing({ planned_start: "2026-04-28" })).description).toContain(
    "Плановый запуск: 28 апреля 2026.",
  );
  expect(stepRow(step({ ends_on: "2026-04-19" })).description).toBe(
    "Документы: 19 апреля 2026, просрочен.",
  );
  expect(stepRow(step()).description).toBe("Документы: без срока.");
});

describe("timelineRange", () => {
  it("range covers whole months, at least three", () => {
    expect(timelineRange([], TODAY)).toEqual({ from: "2026-04-01", to: "2026-06-30" });
    expect(timelineRange([], "2026-12-23")).toEqual({ from: "2026-12-01", to: "2027-02-28" });
  });

  it("covers bars, steps, planned launches and today", () => {
    const steps = [step({ starts_on: "2026-01-15" }), step({ ends_on: "2026-07-02" })];
    expect(timelineRange([project({ steps })], TODAY)).toEqual({ from: "2026-01-01", to: "2026-07-31" });
    expect(timelineRange([preparing({ planned_start: "2028-02-10" })], TODAY).to).toBe("2028-02-29");
    const old = project({ status: "won", finished_at: "2026-03-31T09:00:00Z" });
    expect(timelineRange([old], "2026-09-01")).toEqual({ from: "2026-02-01", to: "2026-09-30" });
  });
});
