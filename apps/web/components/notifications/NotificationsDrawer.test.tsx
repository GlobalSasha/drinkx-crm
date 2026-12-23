import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import type { NotificationOut } from "@/lib/types";

const h = vi.hoisted(() => ({ push: vi.fn(), read: vi.fn(), items: [] as unknown[] }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: h.push }) }));
vi.mock("./PushSettings", () => ({ PushSettings: () => null }));
vi.mock("@/lib/hooks/use-notifications", () => ({
  useNotificationsList: () => ({ data: { items: h.items, unread: 1 }, refetch: vi.fn() }),
  useMarkRead: () => ({ mutate: h.read }),
  useMarkAllRead: () => ({ mutate: vi.fn() }),
  useDismissNotification: () => ({ mutate: vi.fn() }),
}));

import { NotificationsDrawer } from "./NotificationsDrawer";

const note = (patch: Partial<NotificationOut>): NotificationOut => ({
  id: "n1", kind: "project_due", title: "Сегодня срок: Документы", body: "Ромашка",
  lead_id: "l1", project_id: "p1", read_at: null, created_at: "2026-12-23T07:00:00Z", ...patch,
});

beforeEach(() => {
  h.push.mockReset();
  h.read.mockReset();
});

it("a project notification has a Russian label and opens the project", async () => {
  h.items = [note({})];
  const onClose = vi.fn();
  render(<NotificationsDrawer open onClose={onClose} />);
  expect(screen.getByText("Срок проекта")).toBeInTheDocument();
  expect(screen.queryByText("project_due")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: /Сегодня срок: Документы/ }));
  expect(h.push).toHaveBeenCalledWith("/projects/p1");
  expect(h.read).toHaveBeenCalledWith("n1");
  expect(onClose).toHaveBeenCalled();
});

it("a notification without a project still opens the lead", async () => {
  h.items = [note({ kind: "mention", project_id: null, title: "Вас упомянули" })];
  render(<NotificationsDrawer open onClose={() => {}} />);
  await userEvent.click(screen.getByRole("button", { name: /Вас упомянули/ }));
  expect(h.push).toHaveBeenCalledWith("/leads/l1");
});
