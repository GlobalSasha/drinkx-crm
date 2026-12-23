import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { LeadListItem } from "@/lib/types";
import { PipelineLeadCard } from "./PipelineLeadCard";
import { DuplicateMarksProvider } from "./DuplicateMarks";
import { ProjectMarksProvider } from "@/components/projects/ProjectMarks";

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
const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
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
    const chip = getByText("копия в базе").closest("[title]");
    expect(chip?.getAttribute("title")).toContain("Кофейня (база)");
  });
});

describe("PipelineLeadCard: метка проекта", () => {
  afterEach(() => {
    cleanup();
    push.mockReset();
  });
  const card = () => (
    <ProjectMarksProvider value={{ "lead-me": { project_id: "p1", status: "running", day: 47 } }}>
      <PipelineLeadCard lead={lead("me")} />
    </ProjectMarksProvider>
  );

  it("видна с днём, высота карточки прежняя", () => {
    render(card());
    expect(screen.getByText("Проект · 47-й день")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Открыть лид Кофейня" })).toHaveClass("h-24", "shrink-0");
  });

  it("ведёт в проект, а не в лид — и мышью, и клавишей", async () => {
    render(card());
    const mark = screen.getByRole("link", { name: "Проект · 47-й день" });
    expect(mark).toHaveAttribute("href", "/projects/p1");
    mark.addEventListener("click", (e) => e.preventDefault());
    await userEvent.click(mark);
    mark.focus();
    await userEvent.keyboard("{Enter}");
    expect(push).not.toHaveBeenCalled();
  });

  it("в тесноте уступают «участник» и подпись дубля, а не день", () => {
    render(
      <ProjectMarksProvider value={{ "lead-other": { project_id: "p1", status: "running", day: 147 } }}>
        <DuplicateMarksProvider
          value={new Map([["lead-other", { kind: "strong" as const, partners: ["Кофейня"] }]])}
        >
          <PipelineLeadCard lead={{ ...lead("other"), open_tasks_count: 2 }} />
        </DuplicateMarksProvider>
      </ProjectMarksProvider>,
    );
    expect(screen.getByText("Проект · 147-й день")).toBeInTheDocument();
    expect(screen.queryByText("участник")).toBeNull();
    expect(screen.getByRole("img", { name: "Вы участник этого лида" })).toBeInTheDocument();
    expect(screen.getByText("дубль")).toHaveClass("sr-only");
  });

  it("одна метка проекта — сегмент остаётся", () => {
    render(
      <ProjectMarksProvider value={{ "lead-me": { project_id: "p1", status: "running", day: 47 } }}>
        <PipelineLeadCard lead={{ ...lead("me"), segment: "АЗС" }} />
      </ProjectMarksProvider>,
    );
    expect(screen.getByTitle("АЗС")).toBeInTheDocument();
  });

  it("без проекта метки нет", () => {
    render(<PipelineLeadCard lead={lead("me")} />);
    expect(screen.queryByText(/Проект/)).toBeNull();
  });
});
