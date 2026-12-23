/** Окно «Перевести в сделку»: что подставлено, что уходит, проверка этапа. */
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";
import type { LeadOut, ProjectOut, Stage } from "@/lib/types";

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api-client", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api-client")>("@/lib/api-client");
  return { ...actual, api: { ...actual.api, get: h.get, post: h.post } };
});

import { ApiError } from "@/lib/api-client";
import { ConvertModal } from "./ConvertModal";
import { testProject } from "./test-project";

const stage = (id: string, name: string, position: number, patch: Partial<Stage> = {}) =>
  ({ id, name, position, pipeline_id: "pipe", is_won: false, is_lost: false, ...patch }) as Stage;
const STAGES = [
  stage("new", "Первый контакт", 0),
  stage("pilot", "Пилотный проект", 1),
  stage("deal", "Договор и оплата", 2),
  stage("make", "Производство", 3),
  stage("won", "Выиграно", 4, { is_won: true }),
  stage("lost", "Отказ", 5, { is_lost: true }),
];

let lead: Partial<LeadOut>;
let stages: Stage[];

async function open(patch: Partial<ProjectOut> = {}, cached?: Partial<LeadOut>) {
  const project = testProject({ equipment: [{ equipment: "S100", quantity: 1 }], ...patch });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 30_000 } },
  });
  if (cached) client.setQueryData(["lead", "l1"], cached);
  render(
    <QueryClientProvider client={client}>
      <ConvertModal project={project} onClose={() => {}} />
    </QueryClientProvider>,
  );
  await screen.findByRole("button", { name: "Перевести в сделку" });
}
const submit = () => userEvent.click(screen.getByRole("button", { name: "Перевести в сделку" }));

beforeEach(() => {
  lead = { id: "l1", pipeline_id: "pipe", stage_id: "pilot", commercial_model: "rental",
    deal_items: [{ equipment: "S400", quantity: 2 }] };
  stages = STAGES;
  h.post.mockReset().mockResolvedValue(testProject({ status: "won", can_edit: false }));
  h.get.mockReset().mockImplementation(async (path: string) => {
    if (path === "/leads/l1") return lead;
    if (path === "/pipelines") return [{ id: "pipe", name: "Продажи", stages }];
    return [];
  });
});

it("prefills the lead's items, its model and the contract stage", async () => {
  await open();
  expect(screen.getByText("На пилоте: S100 × 1")).toBeInTheDocument();
  expect(screen.queryByText(/взято из пилота|заменят позиции/)).toBeNull();
  expect(screen.getByLabelText("Оборудование, позиция 1")).toHaveValue("S400");
  expect(screen.getByLabelText("Сумма, позиция 1")).toHaveValue("");
  expect(screen.getByRole("button", { name: "Аренда" })).toHaveAttribute("aria-pressed", "true");
  const select = screen.getByLabelText("Этап воронки");
  expect(select).toHaveValue("deal");
  expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual([
    "Пилотный проект", "Договор и оплата", "Производство", "Выиграно",
  ]);
  await userEvent.type(screen.getByLabelText("Сумма, позиция 1"), "1 000 000");
  await submit();
  expect(h.post).toHaveBeenCalledWith("/projects/p1/convert", {
    deal_items: [{ equipment: "S400", quantity: 2, amount: 1000000 }],
    commercial_model: "rental",
    stage_id: "deal",
  });
});

it("without a contract stage the user must choose", async () => {
  stages = STAGES.filter((s) => s.id !== "deal");
  await open();
  await submit();
  expect(h.post).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent("Выберите этап");
  await userEvent.selectOptions(screen.getByLabelText("Этап воронки"), "make");
  await submit();
  expect(h.post).toHaveBeenCalledWith("/projects/p1/convert", expect.objectContaining({ stage_id: "make" }));
});

it("a lead already past the contract keeps its stage", async () => {
  lead.stage_id = "make";
  await open();
  expect(screen.queryByLabelText("Этап воронки")).toBeNull();
  expect(screen.getByText(/Лид уже на этапе «Производство», этап не изменится/)).toBeInTheDocument();
});

it("removing every row keeps the lead's deal and says so", async () => {
  lead.deal_items = [{ equipment: "S300", quantity: 20, amount: 5000 }];
  await open();
  expect(screen.getByLabelText("Сумма, позиция 1")).toHaveValue("5000");
  await userEvent.click(screen.getByLabelText("Удалить позицию 1"));
  expect(screen.getByText("Позиций нет — сделка в карточке лида останется прежней")).toBeInTheDocument();
  await submit();
  expect(h.post).toHaveBeenCalledWith("/projects/p1/convert", expect.objectContaining({ deal_items: [] }));
});

it.each([
  ["a sum typed by hand on the lead", { deal_items: [{ equipment: "S400", quantity: 2 }], deal_amount: 900000 }],
  ["old fields without a list", { deal_items: [], deal_equipment: null, deal_quantity: 5 }],
  ["no items at all", { deal_items: [] }],
])("unchanged items are not sent: %s", async (_, patch) => {
  Object.assign(lead, patch);
  await open();
  await submit();
  expect(h.post).toHaveBeenCalledWith("/projects/p1/convert", expect.objectContaining({ deal_items: [] }));
});

it("a lead without items starts with one empty row; no pilot equipment, no pilot line", async () => {
  lead.deal_items = [];
  await open({ equipment: [] });
  expect(screen.getByLabelText("Оборудование, позиция 1")).toHaveValue("");
  expect(screen.queryByLabelText("Оборудование, позиция 2")).toBeNull();
  expect(screen.queryByText(/На пилоте/)).toBeNull();
  await userEvent.type(screen.getByLabelText("Сумма, позиция 1"), "500");
  await submit();
  expect(h.post).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent("Укажите оборудование");
});

it("the economic-buyer check is explained in Russian", async () => {
  h.post.mockRejectedValueOnce(
    new ApiError(409, {
      detail: { message: "Blocked", violations: [{ code: "economic_buyer_required", message: "Economic Buyer", hard: false }] },
    }),
  );
  await open();
  await submit();
  expect(await screen.findByText("Не указан контакт, который принимает решение о покупке")).toBeInTheDocument();
  expect(screen.queryByText("Economic Buyer")).toBeNull();
});

it("prefills from the fresh lead, not from the cache", async () => {
  await open({}, { ...lead, deal_items: [{ equipment: "S100", quantity: 9 }] });
  expect(screen.getByLabelText("Оборудование, позиция 1")).toHaveValue("S400");
});

it.each(["Оборудование, позиция 1", "Количество, позиция 1", "Сумма, позиция 1"])(
  "Enter in «%s» does not convert",
  async (label) => {
    await open();
    await userEvent.type(screen.getByLabelText(label), "5{Enter}");
    expect(h.post).not.toHaveBeenCalled();
  },
);

it("asks for a model when the lead has none", async () => {
  lead.commercial_model = null;
  await open();
  await submit();
  expect(h.post).not.toHaveBeenCalled();
  expect(screen.getByText("Выберите: продажа или аренда")).toBeInTheDocument();
});

const gate = (hard: boolean) =>
  new ApiError(409, {
    detail: {
      message: "Stage transition blocked by gate criteria",
      violations: [{ code: "x", message: "Нужен контакт ЛПР", hard }],
    },
  });

it("409 shows the reasons and repeats the request with a skip reason", async () => {
  h.post.mockRejectedValueOnce(gate(false));
  await open();
  await userEvent.type(screen.getByLabelText("Сумма, позиция 1"), "500");
  await submit();
  expect(await screen.findByText("Нужен контакт ЛПР")).toBeInTheDocument();
  // введённое на месте
  expect(screen.getByLabelText("Сумма, позиция 1")).toHaveValue("500");
  const again = screen.getByRole("button", { name: "Перевести без проверки" });
  await userEvent.click(again);
  expect(h.post).toHaveBeenCalledTimes(1);
  await userEvent.type(screen.getByLabelText("Почему продолжаем без этого"), "ЛПР в отпуске");
  await userEvent.click(again);
  expect(h.post).toHaveBeenLastCalledWith("/projects/p1/convert", {
    deal_items: [{ equipment: "S400", quantity: 2, amount: 500 }],
    commercial_model: "rental",
    stage_id: "deal",
    gate_skipped: true,
    skip_reason: "ЛПР в отпуске",
  });
});

it("a network failure of the skip attempt keeps the reason and the skip mode", async () => {
  h.post.mockRejectedValueOnce(gate(false)).mockRejectedValueOnce(new TypeError("Failed to fetch"));
  await open();
  await submit();
  await userEvent.type(await screen.findByLabelText("Почему продолжаем без этого"), "ЛПР в отпуске");
  await userEvent.click(screen.getByRole("button", { name: "Перевести без проверки" }));
  expect(await screen.findByText(/Не удалось сохранить/)).toBeInTheDocument();
  expect(screen.getByLabelText("Почему продолжаем без этого")).toHaveValue("ЛПР в отпуске");
  await userEvent.click(screen.getByRole("button", { name: "Перевести без проверки" }));
  expect(h.post).toHaveBeenLastCalledWith(
    "/projects/p1/convert",
    expect.objectContaining({ gate_skipped: true, skip_reason: "ЛПР в отпуске" }),
  );
});

it("a hard violation cannot be skipped", async () => {
  h.post.mockRejectedValueOnce(gate(true));
  await open();
  await submit();
  expect(await screen.findByText("Нужен контакт ЛПР")).toBeInTheDocument();
  expect(screen.queryByLabelText("Почему продолжаем без этого")).toBeNull();
});

it("shows the returned status, including a lead closed as lost", async () => {
  h.post.mockResolvedValue(testProject({ status: "lost", can_edit: false, lead_closed: true }));
  await open();
  await submit();
  expect(await screen.findByText("Отказ")).toBeInTheDocument();
  expect(screen.getByText(/Лид закрыт как отказ/)).toBeInTheDocument();
});
