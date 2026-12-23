import { describe, expect, it } from "vitest";
import { filesCount, modifiedLabel, sharedNote, sizeLabel } from "./drive-files";

const plain = (s: string | null) => s?.replace(/\s/g, " ") ?? null;

describe("подписи файлов", () => {
  it("склоняет «файл»", () => {
    expect([0, 1, 3, 11, 21, 112].map((n) => plain(filesCount(n)))).toEqual([
      "0 файлов", "1 файл", "3 файла", "11 файлов", "21 файл", "112 файлов",
    ]);
  });

  it("размер, а у документов Google — их тип", () => {
    expect(plain(sizeLabel({ kind: "word", size: 146 * 1024 }))).toBe("146 КБ");
    expect(plain(sizeLabel({ kind: "powerpoint", size: 8.4 * 1024 ** 2 }))).toBe("8,4 МБ");
    expect(plain(sizeLabel({ kind: "pdf", size: 10 }))).toBe("1 КБ");
    expect(sizeLabel({ kind: "gdoc", size: 5000 })).toBe("Google Документ");
    expect(sizeLabel({ kind: "other", size: null })).toBeNull();
  });

  it("дата изменения", () => {
    const now = new Date(2026, 11, 23, 15, 0);
    const at = (...a: [number, number, number, number, number]) => new Date(...a).toISOString();
    expect(modifiedLabel(at(2026, 11, 23, 14, 32), now)).toBe("Сегодня, 14:32");
    expect(modifiedLabel(at(2026, 11, 22, 23, 59), now)).toBe("Вчера, 23:59");
    expect(plain(modifiedLabel(at(2026, 10, 24, 16, 20), now))).toMatch(/^24 нояб\.?, 16:20$/);
    expect(plain(modifiedLabel(at(2025, 10, 24, 16, 20), now))).toMatch(/^24 нояб\.? 2025/);
    expect(modifiedLabel(null, now)).toBeNull();
  });

  it("общая папка", () => {
    expect(sharedNote(0)).toBeNull();
    expect(sharedNote(1)).toBe("Эта же папка у ещё одного лида");
    expect(sharedNote(3)).toBe("Эта же папка у ещё 3 лидов");
  });
});
