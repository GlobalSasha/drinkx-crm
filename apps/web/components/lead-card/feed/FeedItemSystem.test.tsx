import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { FeedItemOut } from "@/lib/types";
import { FeedItemSystem } from "./FeedItemSystem";

const item = (payload_json: Record<string, unknown>, body = "Текст сервера") =>
  ({
    id: "a1", type: "system", body, payload_json, created_at: "2026-12-23T09:00:00Z",
  }) as unknown as FeedItemOut;

describe("FeedItemSystem — события проекта", () => {
  it.each([
    ["created", "Проект создан"],
    ["launched", "Пилот запущен"],
    ["won", "Проект завершён успешно"],
    ["lost", "Проект завершён отказом"],
    ["resumed", "Проект возвращён в работу"],
  ])("%s → «%s» со ссылкой", (event, text) => {
    render(<FeedItemSystem item={item({ source: "project", event, project_id: "p1" }, "Событие: Пилот: склад")} />);
    expect(screen.getByText(text, { exact: false })).toBeInTheDocument();
    expect(screen.getByText(/Пилот: склад/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Открыть проект" })).toHaveAttribute("href", "/projects/p1");
  });

  it.each([
    ["незнакомое событие", { source: "project", event: "paused", project_id: "p1" }],
    ["другой источник", { source: "merge", event: "created" }],
  ])("%s — текст сервера, как раньше", (_, payload) => {
    render(<FeedItemSystem item={item(payload)} />);
    expect(screen.getByText("Текст сервера")).toBeInTheDocument();
    expect(screen.queryByRole("link")).toBeNull();
  });
});
