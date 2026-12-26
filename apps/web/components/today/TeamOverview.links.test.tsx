import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { push } = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/lib/hooks/use-me", () => ({ useMe: () => ({ data: { name: "Анна" } }) }));
vi.mock("@/lib/hooks/use-company", () => {
  const row = (user_id: string, name: string) => ({
    user_id, name, role: "manager", active_minutes: 90, active_daily: [], new_leads: 1, actions: 12,
    stage_moves: 2, kp_sent: 0, stuck: 5, in_work: 0, tasks_done: 0, tasks_overdue: 0, last_active_at: null,
  });
  return {
    useCompanyInflow: () => ({ isLoading: false, data: undefined }),
    useCompanyManagers: () => ({
      isLoading: false,
      isError: false,
      data: {
        managers: [row("u1", "Кирилл"), row("u2", "Дмитрий")],
        alerts: [
          { type: "silent", user_id: "u1", name: "Кирилл", days: 3 },
          { type: "stuck", user_id: "u2", name: "Дмитрий", count: 5 },
        ],
      },
    }),
  };
});
vi.mock("@/components/today/BudgetCard", () => ({ BudgetCard: () => null }));
vi.mock("@/components/today/DigestCard", () => ({ DigestCard: () => null }));
vi.mock("@/components/today/InflowCard", () => ({ InflowCard: () => null }));
vi.mock("@/components/today/ReactionCard", () => ({ ReactionCard: () => null }));
vi.mock("@/components/today/ManagerSpeedCard", () => ({ ManagerSpeedCard: () => null }));
vi.mock("@/components/today/VoiceCard", () => ({ VoiceCard: () => null }));
vi.mock("@/components/today/BrandsCard", () => ({ BrandsCard: () => null }));
vi.mock("@/components/today/CitiesProductsCard", () => ({ CitiesProductsCard: () => null }));

import { TeamOverview } from "./TeamOverview";

describe("/today руководителя: переходы к менеджеру", () => {
  beforeEach(() => push.mockClear());

  it("предупреждение открывает страницу своего менеджера", () => {
    render(<TeamOverview />);
    expect(screen.getByRole("link", { name: "Кирилл не заходил 3 дня" })).toHaveAttribute("href", "/team/u1");
    expect(
      screen.getByRole("link", { name: "Дмитрий: 5 лидов стоят без движения 7+ дней" }),
    ).toHaveAttribute("href", "/team/u2");
  });

  it("нажатие в любом месте строки открывает менеджера", async () => {
    render(<TeamOverview />);
    const row = screen.getAllByRole("row").find((r) => r.textContent?.includes("Дмитрий"))!;
    await userEvent.click(row.querySelectorAll("td")[3]);
    expect(push).toHaveBeenCalledTimes(1);
    expect(push).toHaveBeenCalledWith("/team/u2");
  });

  it("имя остаётся ссылкой и не открывает страницу дважды", async () => {
    render(<TeamOverview />);
    const link = screen.getAllByRole("link").find((a) => a.closest("tr")?.textContent?.includes("Дмитрий"))!;
    link.addEventListener("click", (e) => e.preventDefault());
    await userEvent.click(link);
    expect(push).not.toHaveBeenCalled();
  });
});
