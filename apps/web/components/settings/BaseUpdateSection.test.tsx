import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// BUG-50: упавший разбор показывался как «Всё решено. Можно применить»,
// а ошибка загрузки улетала необработанной.

const h = vi.hoisted(() => ({
  mutateAsync: vi.fn(),
  createState: { isPending: false, isError: false, error: null as Error | null },
  job: { data: undefined as unknown },
  apply: { isPending: false, isError: false, error: null as Error | null, mutate: vi.fn() },
}));

vi.mock("@/lib/hooks/use-base-update", () => ({
  useCreateIngestJob: () => ({ mutateAsync: h.mutateAsync, ...h.createState }),
  useIngestJob: () => h.job,
  useIngestJobConflicts: () => ({ data: [] }),
  useApplyResolutions: () => h.apply,
}));
vi.mock("./base-update/ConflictCard", () => ({ ConflictCard: () => null }));

import { BaseUpdateSection } from "./BaseUpdateSection";

async function upload() {
  const input = document.querySelector('input[type="file"]') as HTMLInputElement;
  const file = new File(["# ЛПР"], "card.md", { type: "text/markdown" });
  fireEvent.change(input, { target: { files: [file] } });
  await act(async () => {
    fireEvent.click(screen.getByText("Загрузить и разобрать"));
  });
}

describe("BaseUpdateSection", () => {
  beforeEach(() => {
    h.mutateAsync.mockReset();
    h.createState = { isPending: false, isError: false, error: null };
    h.job = { data: undefined };
    h.apply = { isPending: false, isError: false, error: null, mutate: vi.fn() };
  });
  afterEach(cleanup);

  it("упавший разбор: ошибка и «Попробовать снова», без «Применить решения»", async () => {
    h.mutateAsync.mockResolvedValue({ id: "job-1" });
    h.job = { data: { status: "failed", error: "Файл не похож на карточку ЛПР", stats_json: null } };
    render(<BaseUpdateSection />);
    await upload();

    expect(screen.getByText("Файл не похож на карточку ЛПР")).toBeTruthy();
    expect(screen.queryByText("Применить решения")).toBeNull();
    expect(screen.queryByText(/Можно применить/)).toBeNull();

    fireEvent.click(screen.getByText("Попробовать снова"));
    expect(screen.getByText(/Перетащите .md-файлы/)).toBeTruthy();
  });

  it("ошибка загрузки не улетает необработанной, файлы остаются выбранными", async () => {
    h.mutateAsync.mockRejectedValue(new Error("Файл больше 5 МБ"));
    render(<BaseUpdateSection />);
    await upload();
    expect(screen.getByText("Загрузить и разобрать")).toBeTruthy();
  });

  it("ошибка применения видна", async () => {
    h.mutateAsync.mockResolvedValue({ id: "job-1" });
    h.job = { data: { status: "ready", error: null, stats_json: null } };
    h.apply = { isPending: false, isError: true, error: new Error("Конфликт"), mutate: vi.fn() };
    render(<BaseUpdateSection />);
    await upload();
    expect(screen.getByText(/Не удалось применить решения/)).toBeTruthy();
  });
});
