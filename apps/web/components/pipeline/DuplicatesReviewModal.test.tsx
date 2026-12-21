import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DuplicateLeadBrief, DuplicatePair } from "@/lib/types";
import { DuplicatesReviewModal, defaultKeep } from "./DuplicatesReviewModal";

const merge = vi.fn();
const trash = vi.fn();
const dismiss = vi.fn();
vi.mock("@/lib/hooks/use-lead-duplicates", () => ({
  useMergePair: () => ({ mutate: merge, isPending: false }),
  useTrashPairLead: () => ({ mutate: trash, isPending: false }),
  useDismissPair: () => ({ mutate: dismiss, isPending: false }),
}));
vi.mock("next/link", () => ({
  default: ({ children, href }: { children: React.ReactNode; href: string }) => (
    <a href={href}>{children}</a>
  ),
}));

function lead(id: string, owner: string | null, extra: Partial<DuplicateLeadBrief> = {}): DuplicateLeadBrief {
  return {
    id, company_name: `Лид ${id}`, assigned_to: owner, owner_name: null,
    stage_id: null, stage_name: "Первый контакт", pipeline_id: null, city: null,
    website: null, phone: null, inn: null, created_at: "2026-11-01T00:00:00Z",
    open_tasks_count: 0, comments_count: 0, ...extra,
  };
}

const manager = { id: "me", role: "manager" };
const poolPair: DuplicatePair = {
  a: lead("pool", null, { comments_count: 9 }),
  b: lead("mine", "me"),
  reasons: ["site", "name"],
  strong: true,
};

describe("defaultKeep", () => {
  it("оставляет свой лид, а не копию из базы, даже если в копии больше работы", () => {
    expect(defaultKeep(poolPair, manager)).toBe("mine");
  });

  it("между своими — тот, где больше работы", () => {
    const pair = { ...poolPair, a: lead("x", "me", { open_tasks_count: 2 }), b: lead("y", "me") };
    expect(defaultKeep(pair, manager)).toBe("x");
  });
});

describe("DuplicatesReviewModal", () => {
  beforeEach(() => {
    merge.mockReset();
    trash.mockReset();
    dismiss.mockReset();
  });
  afterEach(cleanup);

  it("объединяет только после подтверждения, копию — в свой лид", () => {
    render(<DuplicatesReviewModal pairs={[poolPair]} me={manager} onClose={() => {}} />);
    expect(screen.getByText(/один сайт, похожее название/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Объединить" }));
    expect(merge).not.toHaveBeenCalled();
    expect(screen.getByText(/Отменить объединение нельзя/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Да, объединить/ }));
    expect(merge).toHaveBeenCalledWith(
      { masterId: "mine", duplicateId: "pool" },
      expect.anything(),
    );
  });

  it("менеджеру не дают удалить лид из базы и выбрать его основным", () => {
    render(<DuplicatesReviewModal pairs={[poolPair]} me={manager} onClose={() => {}} />);
    expect(screen.queryByRole("button", { name: /в корзину/ })).toBeNull();
    expect(screen.getAllByRole("radio")).toHaveLength(1);
  });

  it("«Это разные клиенты» отправляет пару", () => {
    render(<DuplicatesReviewModal pairs={[poolPair]} me={manager} onClose={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Это разные клиенты" }));
    expect(dismiss).toHaveBeenCalledWith(["pool", "mine"], expect.anything());
  });

  it("руководитель может отправить второй лид в корзину", () => {
    const pair = { ...poolPair, a: lead("k", "kirill"), b: lead("d", "dima") };
    render(<DuplicatesReviewModal pairs={[pair]} me={{ id: "boss", role: "head" }} onClose={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Второй — в корзину" }));
    fireEvent.click(screen.getByRole("button", { name: /Да, в корзину/ }));
    expect(trash).toHaveBeenCalledWith("d", expect.anything());
  });

  it("когда пар не осталось — пишет, что всё разобрано", () => {
    render(<DuplicatesReviewModal pairs={[]} me={manager} onClose={() => {}} />);
    expect(screen.getByText("Все дубли разобраны")).toBeTruthy();
  });
});
