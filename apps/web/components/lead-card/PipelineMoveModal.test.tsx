import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PipelineMoveModal } from "./PipelineMoveModal";

// Перенос «в ту же воронку» сервер отклоняет — окно не даёт его выбрать.

const h = vi.hoisted(() => ({
  pipelines: [] as unknown[],
  mutateAsync: vi.fn(),
}));
vi.mock("@/lib/hooks/use-pipelines", () => ({
  usePipelines: () => ({ data: h.pipelines, isLoading: false }),
}));
vi.mock("@/lib/hooks/use-lead-v2", () => ({
  useChangeLeadPipeline: () => ({ mutateAsync: h.mutateAsync, isPending: false }),
}));
vi.mock("@/components/ui/Modal", () => ({
  Modal: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));

function pipeline(id: string, name: string) {
  return {
    id,
    name,
    stages: [{ id: `${id}-s1`, name: "Новые", position: 0, is_won: false, is_lost: false }],
  };
}

function renderModal() {
  render(<PipelineMoveModal leadId="l1" currentPipelineId="p1" onClose={() => {}} />);
}

describe("PipelineMoveModal", () => {
  beforeEach(() => {
    h.mutateAsync.mockReset();
    h.mutateAsync.mockResolvedValue({});
  });
  afterEach(cleanup);

  it("текущую воронку выбрать нельзя, и окно открывается без выбора", () => {
    h.pipelines = [pipeline("p1", "Продажи"), pipeline("p2", "Сети")];
    renderModal();
    const current = screen.getByRole("option", { name: /Продажи — лид уже здесь/ }) as HTMLOptionElement;
    expect(current.disabled).toBe(true);
    expect((screen.getByLabelText("Воронка") as HTMLSelectElement).value).toBe("");
    expect((screen.getByRole("button", { name: "Перенести" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("другую воронку выбрать и перенести можно", async () => {
    h.pipelines = [pipeline("p1", "Продажи"), pipeline("p2", "Сети")];
    renderModal();
    fireEvent.change(screen.getByLabelText("Воронка"), { target: { value: "p2" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Перенести" }));
    });
    expect(h.mutateAsync).toHaveBeenCalledWith({ pipeline_id: "p2", stage_id: "p2-s1" });
  });

  it("после переноса сообщает, на какой этап встал лид", async () => {
    h.pipelines = [pipeline("p1", "Продажи"), pipeline("p2", "Сети")];
    const onSuccess = vi.fn();
    render(
      <PipelineMoveModal leadId="l1" currentPipelineId="p1" onClose={() => {}} onSuccess={onSuccess} />,
    );
    fireEvent.change(screen.getByLabelText("Воронка"), { target: { value: "p2" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Перенести" }));
    });
    expect(onSuccess).toHaveBeenCalledWith(expect.objectContaining({ id: "p2-s1" }));
  });

  it("других воронок нет — так и сказано", () => {
    h.pipelines = [pipeline("p1", "Продажи")];
    renderModal();
    expect(screen.getByText(/Других воронок нет/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Перенести" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
