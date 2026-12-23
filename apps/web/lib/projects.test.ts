import { describe, expect, it } from "vitest";
import { dateLabel, markLabel, mskDate, statusLabel } from "./projects";

describe("statusLabel", () => {
  it.each([
    ["preparation", null, "Подготовка"],
    ["running", 1, "Идёт · 1-й день"],
    ["running", 47, "Идёт · 47-й день"],
    ["won", 60, "Успешно · 60 дней"],
    ["won", 1, "Успешно · 1 день"],
    ["won", 2, "Успешно · 2 дня"],
    ["won", 5, "Успешно · 5 дней"],
    ["won", 11, "Успешно · 11 дней"],
    ["won", 21, "Успешно · 21 день"],
    ["won", null, "Успешно · без запуска"],
    ["lost", 12, "Отказ"],
    ["lost", null, "Отказ"],
  ] as const)("%s, day %s → %s", (status, day, label) => {
    expect(statusLabel({ status, day })).toBe(label);
  });
});

describe("markLabel", () => {
  it.each([
    ["preparation", null, "Проект · подготовка"],
    ["running", 47, "Проект · 47-й день"],
  ] as const)("%s, day %s → %s", (status, day, label) => {
    expect(markLabel({ project_id: "p1", status, day })).toBe(label);
  });
});

it("dateLabel names the year only when it is not the current one", () => {
  expect(dateLabel("2026-03-08", "2026-12-23")).toBe("8 марта");
  expect(dateLabel("2027-01-15", "2026-12-23")).toBe("15 января 2027");
  expect(dateLabel("2026-03-08")).toBe("8 марта 2026");
});

describe("mskDate", () => {
  it("gives the Moscow date, not the UTC one", () => {
    expect(mskDate("2026-03-07T20:59:59Z")).toBe("2026-03-07");
    expect(mskDate("2026-03-07T21:00:00Z")).toBe("2026-03-08");
    expect(mskDate(new Date("2026-12-31T22:00:00Z"))).toBe("2027-01-01");
  });
});
