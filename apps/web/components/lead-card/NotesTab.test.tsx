import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NotesTab } from "./NotesTab";

// BUG-46: участник лида видел поле «Написать заметку…», а сервер на запись
// отвечает ему 403 — заметка молча пропадала.

let createState = { isError: false };
vi.mock("@/lib/hooks/use-notes", () => ({
  useNotes: () => ({
    data: [
      {
        id: "n1",
        text: "Звонить после обеда",
        author_id: "me",
        author_name: "Кирилл",
        created_at: "2026-12-01T10:00:00Z",
      },
    ],
    isLoading: false,
    isError: false,
  }),
  useCreateNote: () => ({ mutate: vi.fn(), isPending: false, ...createState }),
  useUpdateNote: () => ({ mutate: vi.fn(), isPending: false }),
  useDeleteNote: () => ({ mutate: vi.fn(), isPending: false }),
}));
vi.mock("@/lib/hooks/use-me", () => ({
  useMe: () => ({ data: { id: "me", role: "manager" } }),
}));

describe("NotesTab", () => {
  afterEach(() => {
    cleanup();
    createState = { isError: false };
  });

  it("ответственный пишет и правит заметки", () => {
    render(<NotesTab leadId="l1" />);
    expect(screen.getByPlaceholderText("Написать заметку…")).toBeTruthy();
    expect(screen.getByLabelText("Редактировать")).toBeTruthy();
  });

  it("участник только читает: ни поля ввода, ни кнопок правки", () => {
    render(<NotesTab leadId="l1" readOnly />);
    expect(screen.getByText("Звонить после обеда")).toBeTruthy();
    expect(screen.queryByPlaceholderText("Написать заметку…")).toBeNull();
    expect(screen.queryByLabelText("Редактировать")).toBeNull();
    expect(screen.queryByLabelText("Удалить")).toBeNull();
  });

  it("ошибка сохранения видна, а не теряется молча", () => {
    createState = { isError: true };
    render(<NotesTab leadId="l1" />);
    expect(screen.getByRole("alert").textContent).toContain("Не удалось сохранить заметку");
  });
});
