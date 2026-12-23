/**
 * План 030, BUG-16: причины блокировки перехода не показывались.
 *
 * FastAPI отдаёт 409 как `{ detail: { message, violations } }`, а окно и
 * доска читали `message` и `violations` с верхнего уровня.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api-client";
import { gateBlockDetail, type Stage } from "@/lib/types";
import { GateModal } from "./GateModal";

const mutate = vi.fn();
vi.mock("@/lib/hooks/use-leads", () => ({
  useMoveStage: () => ({ mutate, isPending: false }),
}));

const STAGE = {
  id: "stage-6",
  pipeline_id: "p-1",
  name: "Договор",
  position: 6,
  color: "#000",
  rot_days: 7,
  probability: 60,
  is_won: false,
  is_lost: false,
  gate_criteria_json: [],
} as Stage;

const BLOCKED = {
  message: "Blocked",
  violations: [{ code: "economic_buyer_required", message: "Нужен ЛПР", hard: false }],
};

const ECONOMIC_BUYER = "Не указан контакт, который принимает решение о покупке";

function submitAndFail(body: unknown, status = 409, stage = STAGE) {
  render(<GateModal leadId="lead-1" targetStage={stage} onClose={vi.fn()} onSuccess={vi.fn()} />);
  fireEvent.click(screen.getByText("Переместить"));
  const [, handlers] = mutate.mock.calls[0];
  handlers.onError(new ApiError(status, body));
}

beforeEach(() => {
  mutate.mockReset();
});

describe("GateModal — отказ 409", () => {
  it("показывает причины из ответа FastAPI", async () => {
    submitAndFail({ detail: BLOCKED });
    expect(await screen.findByText(ECONOMIC_BUYER)).toBeInTheDocument();
    expect(screen.getByText("Лид не проходит проверку этапа:")).toBeInTheDocument();
    expect(screen.queryByText("Blocked")).toBeNull();
  });

  it("критерий подсвечивает по исходному тексту сервера", async () => {
    submitAndFail({ detail: BLOCKED }, 409, { ...STAGE, gate_criteria_json: ["Нужен ЛПР", "Есть бюджет"] });
    await screen.findByText(ECONOMIC_BUYER);
    expect(screen.getByRole("button", { name: "Нужен ЛПР" })).toHaveClass("border-rose/20");
    expect(screen.getByRole("button", { name: "Есть бюджет" })).not.toHaveClass("border-rose/20");
  });

  it("понимает и тело без обёртки detail", async () => {
    submitAndFail(BLOCKED);
    expect(await screen.findByText(ECONOMIC_BUYER)).toBeInTheDocument();
  });

  it("пустое тело не роняет окно", async () => {
    submitAndFail(null);
    expect(await screen.findByText("Переход заблокирован")).toBeInTheDocument();
  });
});

describe("gateBlockDetail", () => {
  it("достаёт тело из detail", () => {
    expect(gateBlockDetail({ detail: BLOCKED })).toEqual(BLOCKED);
  });
  it("тело без обёртки возвращает как есть", () => {
    expect(gateBlockDetail(BLOCKED)).toEqual(BLOCKED);
  });
  it("detail-строка (обычная ошибка FastAPI) не выдаётся за список причин", () => {
    expect(gateBlockDetail({ detail: "Conflict" })?.violations).toBeUndefined();
  });
  it.each([null, undefined, "text", 42])("%s → null", (body) => {
    expect(gateBlockDetail(body)).toBeNull();
  });
});
