import { QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api-client";
import type { Stage } from "@/lib/types";

// Сервер отказал — человек видит сообщение, а не тишину. Действия, у которых
// нет своего текста ошибки на экране, показывают общее окно ErrorToast.

const { api } = vi.hoisted(() => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn(), postFormData: vi.fn() },
}));
vi.mock("@/lib/api-client", async (original) => ({
  ...(await original<typeof import("@/lib/api-client")>()),
  api,
}));
import { createQueryClient } from "@/lib/query-client";
import { useErrorToast } from "@/lib/store/error-toast";
import { useDeleteAutomation } from "@/lib/hooks/use-automations";
import { useResolveConflict } from "@/lib/hooks/use-base-update";
import { useDeleteCustomAttribute, useReorderCustomAttributes } from "@/lib/hooks/use-custom-attributes";
import { useCreateActivity, useUpdateComment } from "@/lib/hooks/use-feed";
import { useDeleteForm, useRotateFormKey, useToggleFormActive } from "@/lib/hooks/use-forms";
import { useAssignInboxMessage } from "@/lib/hooks/use-inbox";
import { useDeleteLeadSource, useCreateLeadSource } from "@/lib/hooks/use-lead-sources";
import { useRestoreLeadTask } from "@/lib/hooks/use-lead-tasks";
import { useUpdateScoreDetails } from "@/lib/hooks/use-lead-v2";
import { useCompleteMyTask } from "@/lib/hooks/use-my-tasks";
import { useDeleteNote, useUpdateNote } from "@/lib/hooks/use-notes";
import { useDismissNotification, useMarkAllRead } from "@/lib/hooks/use-notifications";
import { useSetDefaultPipeline } from "@/lib/hooks/use-pipelines";
import {
  useCreateProduct, useDeactivateProduct, useSeedStarterCatalog, useUpdateProduct,
} from "@/lib/hooks/use-products";
import {
  useApplyToDeal, useDeleteQuote, useSetQuoteStatus, useUpdateQuote,
} from "@/lib/hooks/use-quotes";
import { useCreateReminder, useDeleteReminder, useUpdateReminder } from "@/lib/hooks/use-reminders";
import { useDeleteTaskFile, useDownloadTaskFile, useUploadLeadFile } from "@/lib/hooks/use-task-files";
import { useDeleteTemplate } from "@/lib/hooks/use-templates";
import { CloseModal } from "@/components/lead-card/CloseModal";
import { NextStepPrompt } from "@/components/lead-card/NextStepPrompt";
import { ErrorToast } from "./ErrorToast";

const show = (ui: ReactNode) =>
  render(
    <QueryClientProvider client={createQueryClient()}>
      {ui}
      <ErrorToast />
    </QueryClientProvider>,
  );

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type AnyMutation = () => { mutate: (vars: any) => void };
const file = new File(["x"], "x.pdf");
const ACTIONS: [string, AnyMutation, unknown][] = [
  ["сохранить КП", () => useUpdateQuote("l1", "q1"), {}],
  ["сменить статус КП", () => useSetQuoteStatus("l1", "q1"), "sent"],
  ["удалить КП", () => useDeleteQuote("l1"), "q1"],
  ["перенести итог КП в сделку", () => useApplyToDeal("l1", "q1"), undefined],
  ["добавить напоминание", useCreateReminder, "x"],
  ["сохранить напоминание", useUpdateReminder, { id: "r1", text: "x" }],
  ["удалить напоминание", useDeleteReminder, "r1"],
  ["закрыть задачу", useCompleteMyTask, { leadId: "l1", taskId: "t1" }],
  ["добавить товар", useCreateProduct, {}],
  ["сохранить товар", useUpdateProduct, { id: "p1" }],
  ["убрать товар", useDeactivateProduct, "p1"],
  ["заполнить каталог", useSeedStarterCatalog, undefined],
  ["сменить основную воронку", useSetDefaultPipeline, "p1"],
  ["удалить шаблон", useDeleteTemplate, "t1"],
  ["удалить поле", useDeleteCustomAttribute, "f1"],
  ["сохранить порядок полей", useReorderCustomAttributes, ["f1"]],
  ["удалить источник", useDeleteLeadSource, "s1"],
  ["сохранить решение", () => useResolveConflict("j1"), { conflictId: "c1", body: {} }],
  ["удалить форму", useDeleteForm, "f1"],
  ["включить или выключить форму", useToggleFormActive, { id: "f1", is_active: true }],
  ["сменить ключ формы", useRotateFormKey, "f1"],
  ["удалить автоматизацию", useDeleteAutomation, "a1"],
  ["сохранить запись", () => useCreateActivity("l1"), { type: "comment", body: "x" }],
  ["сохранить комментарий", () => useUpdateComment("l1"), { activityId: "a1", body: "x" }],
  ["загрузить файл", () => useUploadLeadFile("l1"), { file }],
  ["открыть файл", useDownloadTaskFile, "a1"],
  ["удалить файл", () => useDeleteTaskFile("l1", "t1"), "a1"],
  ["сохранить заметку", () => useUpdateNote("l1"), { noteId: "n1", text: "x" }],
  ["удалить заметку", () => useDeleteNote("l1"), "n1"],
  ["вернуть задачу из архива", () => useRestoreLeadTask("l1"), "t1"],
  ["сохранить оценку", () => useUpdateScoreDetails("l1"), {}],
  ["отметить уведомления прочитанными", useMarkAllRead, undefined],
  ["убрать уведомление", useDismissNotification, "n1"],
  ["привязать сообщение к лиду", useAssignInboxMessage, { id: "m1", lead_id: "l1" }],
];

function Run({ hook, vars }: { hook: AnyMutation; vars: unknown }) {
  const { mutate } = hook();
  return <button onClick={() => mutate(vars)}>сделать</button>;
}

describe("отказ сервера виден", () => {
  beforeEach(() => {
    for (const call of Object.values(api)) call.mockReset().mockRejectedValue(new Error("500"));
    act(() => useErrorToast.getState().hide());
  });

  it.each(ACTIONS)("не удалось %s", async (name, hook, vars) => {
    show(<Run hook={hook} vars={vars} />);
    fireEvent.click(screen.getByText("сделать"));
    expect(await screen.findByText(`Не удалось ${name}. Попробуйте ещё раз.`)).toBeInTheDocument();
  });

  it("причину по-русски показывает, английскую — нет", async () => {
    api.delete.mockRejectedValue(
      new ApiError(409, { detail: { code: "in_use", message: "Шаблон используется в автоматизации." } }),
    );
    show(<Run hook={useDeleteTemplate} vars="t1" />);
    fireEvent.click(screen.getByText("сделать"));
    expect(
      await screen.findByText("Не удалось удалить шаблон. Шаблон используется в автоматизации."),
    ).toBeInTheDocument();

    api.delete.mockRejectedValue(new ApiError(400, { detail: "Only draft quotes can be deleted" }));
    show(<Run hook={() => useDeleteQuote("l1")} vars="q1" />);
    fireEvent.click(screen.getAllByText("сделать")[1]!);
    expect((await screen.findAllByText("Не удалось удалить КП. Попробуйте ещё раз."))[0]).toBeInTheDocument();
  });

  it("слишком большой файл: говорит об этом, а не «попробуйте ещё раз»", async () => {
    api.postFormData.mockRejectedValue(new ApiError(413, { detail: "file too large" }));
    show(<Run hook={() => useUploadLeadFile("l1")} vars={{ file }} />);
    fireEvent.click(screen.getByText("сделать"));
    expect(
      await screen.findByText("Не удалось загрузить файл. Файл слишком большой."),
    ).toBeInTheDocument();
  });

  it("где ошибка уже показана на месте, общее окно молчит", async () => {
    show(<Run hook={useCreateLeadSource} vars={{ name: "x" }} />);
    await act(async () => fireEvent.click(screen.getByText("сделать")));
    expect(screen.queryByText(/Не удалось/)).toBeNull();
  });

  it("сообщение уходит само", async () => {
    vi.useFakeTimers();
    try {
      show(null);
      act(() => useErrorToast.getState().show("Не удалось"));
      expect(screen.getByText("Не удалось")).toBeInTheDocument();
      act(() => vi.advanceTimersByTime(7000));
      expect(screen.queryByText("Не удалось")).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("«Запланируйте следующий шаг»", async () => {
    show(<NextStepPrompt leadId="l1" company="Ромашка" onSaved={vi.fn()} onSkip={vi.fn()} />);
    fireEvent.change(screen.getAllByRole("textbox")[0]!, { target: { value: "Позвонить" } });
    fireEvent.click(screen.getByRole("button", { name: /Сохранить|Запланировать|Поставить|Добавить/ }));
    expect(await screen.findByText(/Не удалось сохранить задачу/)).toBeInTheDocument();
  });

  it("закрытие сделки как выигранной", async () => {
    show(
      <CloseModal
        leadId="l1"
        wonStage={{ id: "won" } as Stage}
        lostStage={null}
        onClose={vi.fn()}
        onSuccess={vi.fn()}
        onLostFlow={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByText(/Выиграна/));
    expect(await screen.findByText(/Не удалось закрыть сделку/)).toBeInTheDocument();
  });
});
