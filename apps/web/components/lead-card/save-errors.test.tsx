import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ContactOut, FeedItemOut, LeadOut } from "@/lib/types";

// Сервер отказал — человек должен это увидеть. Раньше эти кнопки молчали.

const { api } = vi.hoisted(() => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
}));
vi.mock("@/lib/api-client", async (original) => ({
  ...(await original<typeof import("@/lib/api-client")>()),
  api,
}));
import { ContactEditModal } from "./ContactEditModal";
import { ContactsTab } from "./ContactsTab";
import { QuoteTab } from "./QuoteTab";
import { FeedItemTask } from "./feed/FeedItemTask";

const contact = {
  id: "c1", lead_id: "l1", name: "Иванова Анна", phone: "+7 900 000-00-00",
  confidence: "medium", verified_status: "verified",
} as ContactOut;
const lead = { id: "l1", primary_contact_id: null } as LeadOut;
const task = (over: Partial<FeedItemOut> = {}) =>
  ({
    id: "t1", lead_id: "l1", type: "task", payload_json: { title: "Позвонить" },
    task_done: false, created_at: "2026-12-20T10:00:00Z", ...over,
  }) as FeedItemOut;
const show = (ui: ReactNode) =>
  render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);

describe("карточка лида — отказ сервера виден", () => {
  beforeEach(() => {
    for (const call of [api.post, api.patch, api.delete]) {
      call.mockReset().mockRejectedValue(new Error("500"));
    }
    api.get.mockReset().mockResolvedValue([]);
  });

  it("правка контакта", async () => {
    const onClose = vi.fn();
    show(<ContactEditModal leadId="l1" contact={contact} onClose={onClose} />);
    fireEvent.click(screen.getByText("Сохранить"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Не удалось сохранить контакт");
    expect(onClose).not.toHaveBeenCalled();
  });

  it("удаление контакта", async () => {
    show(<ContactEditModal leadId="l1" contact={contact} onClose={vi.fn()} />);
    fireEvent.click(screen.getByText("Удалить контакт"));
    fireEvent.click(screen.getByText("Точно удалить"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Не удалось удалить контакт");
  });

  it("телефон длиннее 30 символов: объясняем, запрос не шлём", () => {
    show(<ContactEditModal leadId="l1" contact={contact} onClose={vi.fn()} />);
    fireEvent.change(screen.getByPlaceholderText("+7 (999) 000-00-00"), {
      target: { value: "+7 (900) 000-00-00, +7 (900) 000-00-01" },
    });
    fireEvent.click(screen.getByText("Сохранить"));
    expect(screen.getByRole("alert")).toHaveTextContent("до 30 символов");
    expect(api.patch).not.toHaveBeenCalled();
  });

  it("назначение основного ЛПР", async () => {
    api.get.mockResolvedValue([contact]);
    show(<ContactsTab lead={lead} />);
    await userEvent.click(await screen.findByLabelText("Действия: Иванова Анна"));
    await userEvent.click(await screen.findByText("Сделать основным"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Не удалось изменить основного ЛПР");
  });

  it("отметка «проверен»", async () => {
    api.get.mockResolvedValue([{ ...contact, verified_status: "to_verify" }]);
    show(<ContactsTab lead={lead} />);
    await userEvent.click(await screen.findByLabelText("Действия: Иванова Анна"));
    await userEvent.click(await screen.findByText("Отметить проверенным"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Не удалось отметить контакт");
  });

  it("новый КП", async () => {
    show(<QuoteTab lead={lead} />);
    fireEvent.click(await screen.findByText("Новый КП"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Не удалось создать КП");
  });

  it("галочка задачи в ленте и «вернуть»", async () => {
    const view = show(<FeedItemTask item={task()} leadId="l1" />);
    fireEvent.click(screen.getByLabelText("Отметить выполненной"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Не удалось закрыть задачу");
    view.unmount();
    show(<FeedItemTask item={task({ task_done: true })} leadId="l1" />);
    fireEvent.click(screen.getByText("вернуть"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Не удалось вернуть задачу");
  });
});
