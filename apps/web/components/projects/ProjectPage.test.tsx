/** Страница проекта: кнопки по статусам, чтение, правка карточек, окна. */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ProjectOut } from "@/lib/types";

const h = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  delete: vi.fn(),
  replace: vi.fn(),
  role: "manager",
}));

vi.mock("@/lib/api-client", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api-client")>("@/lib/api-client");
  return {
    ...actual,
    api: { ...actual.api, get: h.get, post: h.post, patch: h.patch, delete: h.delete },
  };
});
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: h.replace }) }));
vi.mock("@/lib/hooks/use-me", () => ({ useMe: () => ({ data: { id: "me", role: h.role } }) }));

import { ApiError } from "@/lib/api-client";
import { mskDate } from "@/lib/projects";
import { ProjectPage } from "./ProjectPage";
import { testProject } from "./test-project";

const RUNNING: Partial<ProjectOut> = {
  status: "running", day: 47, started_on: "2026-03-08", missing: [], no_dates: false,
};
const WON: Partial<ProjectOut> = {
  ...RUNNING, status: "won", finished_at: "2026-04-23T09:00:00Z", can_edit: false,
};
const POINT = { id: "t1", name: "Склад", status: "preparing", problem: null, started_on: null, note: null } as const;

let current: ProjectOut;
let client: QueryClient;

async function open(patch: Partial<ProjectOut> = {}) {
  current = testProject(patch);
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ProjectPage projectId="p1" />
    </QueryClientProvider>,
  );
  await screen.findByRole("heading", { level: 1 });
}

const button = (name: string | RegExp) => screen.queryByRole("button", { name });
const conflict = (detail: string) => new ApiError(409, { detail });

beforeEach(() => {
  for (const mock of [h.get, h.post, h.patch, h.delete, h.replace]) mock.mockReset();
  h.role = "manager";
  h.get.mockImplementation(async (path: string) => {
    if (path === "/projects/p1") return current;
    if (path === "/projects/people") {
      return [
        { name: "Ольга", role: "Инженер", phone: "+7 900 000-00-01" },
        { name: "Ольга", role: "Логист", phone: null },
      ];
    }
    if (path === "/leads/l1/contacts") return [{ id: "c1", name: "Пётр", title: "Директор", phone: null, email: null }];
    if (path === "/leads/l1/drive") return { enabled: false, folder: null, missing: false };
    return [];
  });
  for (const mock of [h.post, h.patch]) mock.mockImplementation(async () => current);
  h.delete.mockResolvedValue(null);
});

describe("buttons by status", () => {
  it("preparation: launch, convert, decline", async () => {
    await open();
    for (const name of ["Пилот запущен", "Перевести в сделку", "Отказ"]) {
      expect(button(name)).toBeInTheDocument();
    }
    expect(button("Вернуть в работу")).toBeNull();
    expect(screen.getByText(/Не заполнено: документы, локации, оборудование, дата запуска/)).toBeInTheDocument();
  });

  it("running: convert and decline only", async () => {
    await open(RUNNING);
    expect(button("Пилот запущен")).toBeNull();
    expect(button("Перевести в сделку")).toBeInTheDocument();
    expect(button("Отказ")).toBeInTheDocument();
    expect(screen.getByLabelText("Дата запуска")).toHaveValue("2026-03-08");
  });

  it("finished: resume, only while the lead is open", async () => {
    await open(WON);
    expect(button("Перевести в сделку")).toBeNull();
    await userEvent.click(button("Вернуть в работу")!);
    expect(h.post).toHaveBeenCalledWith("/projects/p1/resume");
  });

  it("finished with a closed lead: no resume", async () => {
    await open({ ...WON, lead_closed: true });
    expect(button("Вернуть в работу")).toBeNull();
  });

  it("a refused resume shows the reason", async () => {
    h.post.mockRejectedValue(conflict("У лида уже есть незавершённый проект"));
    await open(WON);
    await userEvent.click(button("Вернуть в работу")!);
    expect(await screen.findByText("У лида уже есть незавершённый проект")).toBeInTheDocument();
  });
});

it("read-only page has no buttons and no inputs", async () => {
  await open({
    ...RUNNING,
    can_edit: false,
    can_manage: false,
    points: [{ ...POINT, status: "problem", problem: "нет розетки" }],
    people: [{ name: "Ольга", role: "Инженер", phone: null }],
  });
  expect(screen.queryAllByRole("button")).toHaveLength(0);
  for (const role of ["textbox", "checkbox", "combobox", "spinbutton"]) {
    expect(screen.queryAllByRole(role)).toHaveLength(0);
  }
  expect(document.querySelector("input, select, textarea")).toBeNull();
  expect(screen.getByText(/нет розетки/)).toBeInTheDocument();
  expect(await screen.findByText("Пётр")).toBeInTheDocument();
});

it("an undated step of a finished project does not ask for a date", async () => {
  await open(WON);
  expect(screen.queryByText("Укажите срок")).toBeNull();
});

describe("launch", () => {
  it("sends a past date and the ticked points; missing items do not block", async () => {
    const user = userEvent.setup();
    await open({ points: [{ ...POINT }, { ...POINT, id: "t2", name: "Офис" }] });
    await user.click(button("Пилот запущен")!);
    const dialog = within(screen.getByRole("dialog"));
    const date = dialog.getByLabelText("Дата запуска");
    expect(date).toHaveValue(mskDate());
    expect(date).toHaveAttribute("max", mskDate());
    expect(dialog.getByText(/документы, локации, оборудование/)).toBeInTheDocument();
    fireEvent.change(date, { target: { value: "2026-03-08" } });
    await user.click(dialog.getByLabelText("Офис"));
    await user.click(dialog.getByRole("button", { name: "Пилот запущен" }));
    expect(h.post).toHaveBeenCalledWith("/projects/p1/launch", {
      started_on: "2026-03-08",
      working_point_ids: ["t2"],
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});

describe("decline", () => {
  it("keeps the lead by default and joins reason with comment", async () => {
    const user = userEvent.setup();
    await open(RUNNING);
    await user.click(button("Отказ")!);
    const dialog = within(screen.getByRole("dialog"));
    const confirm = dialog.getByRole("button", { name: "Завершить отказом" });
    expect(confirm).toBeDisabled();
    expect(dialog.getByLabelText(/Оставить лид на этапе/)).toBeChecked();
    await user.click(dialog.getByRole("button", { name: "Другое" }));
    expect(confirm).toBeDisabled();
    await user.type(dialog.getByLabelText(/Комментарий/), "переезд");
    await user.click(confirm);
    expect(h.post).toHaveBeenCalledWith("/projects/p1/decline", {
      reason: "Другое — переезд",
      close_lead: false,
    });
  });
});

describe("steps", () => {
  it("tick and date are saved right in the row", async () => {
    const user = userEvent.setup();
    await open();
    await user.click(screen.getByLabelText("Готово: Документы"));
    expect(h.patch).toHaveBeenCalledWith("/projects/p1/steps/s1", { done: true });
    const date = screen.getByLabelText("Срок: Документы");
    fireEvent.change(date, { target: { value: "2027-01-15" } });
    fireEvent.blur(date);
    await waitFor(() =>
      expect(h.patch).toHaveBeenLastCalledWith("/projects/p1/steps/s1", { ends_on: "2027-01-15" }),
    );
  });

  it("a year typo is not sent", async () => {
    await open();
    const date = screen.getByLabelText("Срок: Документы");
    fireEvent.change(date, { target: { value: "0206-01-15" } });
    fireEvent.blur(date);
    expect(await screen.findByText("Проверьте дату: год должен быть от 2020 до 2100")).toBeInTheDocument();
    expect(h.patch).not.toHaveBeenCalled();
    expect(date).toHaveValue("0206-01-15");
  });
});

describe("points", () => {
  it("«Есть проблема» is not saved without a text", async () => {
    const user = userEvent.setup();
    await open({ points: [{ ...POINT }] });
    await user.selectOptions(screen.getByLabelText("Статус: Склад"), "problem");
    await user.click(button("Сохранить")!);
    expect(h.patch).not.toHaveBeenCalled();
    expect(screen.getByText("Напишите, что мешает")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Что мешает"), "нет розетки");
    await user.click(button("Сохранить")!);
    expect(h.patch).toHaveBeenCalledWith(
      "/projects/p1/points/t1",
      expect.objectContaining({ status: "problem", problem: "нет розетки" }),
    );
  });

  it("other statuses are saved at once", async () => {
    await open({ points: [{ ...POINT }] });
    await userEvent.selectOptions(screen.getByLabelText("Статус: Склад"), "ready");
    expect(h.patch).toHaveBeenCalledWith("/projects/p1/points/t1", { status: "ready" });
  });
});

describe("lists", () => {
  async function addEquipment(user: ReturnType<typeof userEvent.setup>, name: string) {
    await user.click(button("Добавить оборудование")!);
    await user.type(screen.getByLabelText("Оборудование, строка 1"), name);
  }

  it("equipment is saved as a whole list", async () => {
    const user = userEvent.setup();
    await open();
    await addEquipment(user, "S400");
    await user.click(button("Ещё позиция")!); // нетронутая строка не уходит
    await user.click(button("Сохранить")!);
    expect(h.patch).toHaveBeenCalledWith("/projects/p1", {
      equipment: [{ equipment: "S400", quantity: 1 }],
    });
  });

  it("typing survives a background refetch", async () => {
    const user = userEvent.setup();
    await open();
    await addEquipment(user, "S400");
    current = testProject({ equipment: [{ equipment: "S100", quantity: 3 }] });
    await client.refetchQueries({ queryKey: ["project", "p1"] });
    expect(screen.getByLabelText("Оборудование, строка 1")).toHaveValue("S400");
  });

  it("a project finished meanwhile: the text stays, the reason shows, the page refetches", async () => {
    const user = userEvent.setup();
    await open();
    await addEquipment(user, "S400");
    h.patch.mockRejectedValue(conflict("Проект завершён, изменить его нельзя"));
    current = testProject(WON);
    await user.click(button("Сохранить")!);
    expect(await screen.findByText("Проект завершён, изменить его нельзя")).toBeInTheDocument();
    expect(await screen.findByText("Успешно · 47 дней")).toBeInTheDocument();
    expect(screen.getByLabelText("Оборудование, строка 1")).toHaveValue("S400");
  });

  it("a suggested person brings role and phone", async () => {
    const user = userEvent.setup();
    await open();
    await user.click(button("Добавить ответственного")!);
    await user.type(screen.getByLabelText("Имя, строка 1"), "оль");
    await user.click(await screen.findByRole("button", { name: /Ольга · Инженер/ }));
    await user.click(button("Сохранить")!);
    expect(h.patch).toHaveBeenCalledWith("/projects/p1", {
      people: [{ name: "Ольга", role: "Инженер", phone: "+7 900 000-00-01" }],
    });
  });
});

describe("delete", () => {
  it("asks first, then returns to the list", async () => {
    const user = userEvent.setup();
    await open();
    await user.click(button("Удалить проект")!);
    expect(h.delete).not.toHaveBeenCalled();
    await user.click(button("Да, удалить")!);
    expect(h.delete).toHaveBeenCalledWith("/projects/p1");
    await waitFor(() => expect(h.replace).toHaveBeenCalledWith("/projects"));
    expect(screen.queryByText("Проект не найден")).toBeNull();
  });

  it("a launched project can be deleted only by head or admin", async () => {
    await open(RUNNING);
    expect(button("Удалить проект")).toBeNull();
  });

  it("head deletes a finished one", async () => {
    h.role = "head";
    await open(WON);
    expect(button("Удалить проект")).toBeInTheDocument();
  });
});

describe("loading failures", () => {
  function fail(status: number) {
    h.get.mockRejectedValue(new ApiError(status, { detail: "x" }));
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retryDelay: 1 } } })}>
        <ProjectPage projectId="p1" />
      </QueryClientProvider>,
    );
  }

  it("404 says so at once", async () => {
    fail(404);
    expect(await screen.findByText("Проект не найден")).toBeInTheDocument();
    expect(h.get.mock.calls.filter(([path]) => path === "/projects/p1")).toHaveLength(1);
  });

  it("other errors offer a retry", async () => {
    fail(500);
    expect(await screen.findByRole("button", { name: "Повторить" })).toBeInTheDocument();
  });
});
