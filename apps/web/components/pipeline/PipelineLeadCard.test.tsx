import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { LeadListItem } from "@/lib/types";
import { PipelineLeadCard } from "./PipelineLeadCard";
import { DuplicateMarksProvider } from "./DuplicateMarks";

// BUG-46: участник лида мог тащить чужую карточку по колонкам — сервер
// отвечал 403, карточка прыгала назад с ошибкой.

const sortableArgs: Array<{ id: string; disabled?: boolean }> = [];
vi.mock("@dnd-kit/sortable", () => ({
  useSortable: (args: { id: string; disabled?: boolean }) => {
    sortableArgs.push(args);
    return {
      attributes: {},
      listeners: {},
      setNodeRef: () => {},
      transform: null,
      transition: undefined,
      isDragging: false,
    };
  },
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/lib/hooks/use-me", () => ({
  useMe: () => ({ data: { id: "me", role: "manager" } }),
}));

function lead(assigned_to: string): LeadListItem {
  return {
    id: `lead-${assigned_to}`,
    company_name: "Кофейня",
    assigned_to,
    created_at: "2026-12-01T10:00:00Z",
    assigned_at: null,
  } as unknown as LeadListItem;
}

describe("PipelineLeadCard: перетаскивание", () => {
  afterEach(() => {
    cleanup();
    sortableArgs.length = 0;
  });

  it("свою карточку менеджер двигает", () => {
    render(<PipelineLeadCard lead={lead("me")} />);
    expect(sortableArgs.at(-1)?.disabled).toBe(false);
  });

  it("карточку, где он только участник, двигать нельзя", () => {
    render(<PipelineLeadCard lead={lead("other")} />);
    expect(sortableArgs.at(-1)?.disabled).toBe(true);
  });
});

describe("PipelineLeadCard: метка дубля", () => {
  afterEach(cleanup);

  it("без пары метки нет", () => {
    const { queryByText } = render(<PipelineLeadCard lead={lead("me")} />);
    expect(queryByText("дубль")).toBeNull();
  });

  it("копия в общей базе подписана на карточке", () => {
    const marks = new Map([["lead-me", { kind: "pool" as const, partners: ["Кофейня (база)"] }]]);
    const { getByText } = render(
      <DuplicateMarksProvider value={marks}>
        <PipelineLeadCard lead={lead("me")} />
      </DuplicateMarksProvider>,
    );
    const chip = getByText("копия в базе");
    expect(chip.getAttribute("title")).toContain("Кофейня (база)");
  });
});
