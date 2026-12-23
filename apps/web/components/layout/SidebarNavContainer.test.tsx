import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({ path: "/today", role: "manager" }));
vi.mock("next/navigation", () => ({ usePathname: () => h.path }));
vi.mock("@/lib/hooks/use-me", () => ({ useMe: () => ({ data: { role: h.role } }) }));
vi.mock("@/lib/hooks/use-notifications", () => ({ useNotificationsBadge: () => ({}) }));
vi.mock("@/lib/hooks/use-incoming", () => ({ useIncomingBadge: () => ({}) }));

import { SidebarNavContainer } from "./SidebarNavContainer";

const show = () =>
  render(<SidebarNavContainer onNotificationsClick={vi.fn()} onSearchClick={vi.fn()} />);

beforeEach(() => {
  h.path = "/today";
});

describe("«Проекты» в меню", () => {
  it.each(["manager", "head", "admin"])("%s: сразу после «Воронки»", (role) => {
    h.role = role;
    show();
    const labels = screen.getAllByRole("link").map((a) => a.textContent);
    expect(labels[labels.indexOf("Воронка") + 1]).toBe("Проекты");
    expect(screen.getByRole("link", { name: "Проекты" })).toHaveAttribute("href", "/projects");
  });

  it.each([
    ["/projects", true],
    ["/projects/p1", true],
    ["/pipeline", false],
  ])("%s: выделен — %s", (path, active) => {
    h.path = path;
    show();
    const link = screen.getByRole("link", { name: "Проекты" });
    expect(link.classList.contains("text-brand-accent-text")).toBe(active);
  });
});
