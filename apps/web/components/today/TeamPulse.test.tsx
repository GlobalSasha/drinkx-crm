import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ManagerRow } from "@/lib/types";
import { TeamPulse } from "./TeamPulse";

function row(p: Partial<ManagerRow>): ManagerRow {
  return {
    user_id: p.name ?? "u",
    name: "—",
    role: "manager",
    active_minutes: 0,
    active_daily: [],
    new_leads: 0,
    actions: 0,
    kp_sent: 0,
    comments: 0,
    stage_moves: 0,
    tasks_done: 0,
    tasks_overdue: 0,
    in_work: 0,
    stuck: 0,
    oldest_stuck_days: 0,
    no_next_step: 0,
    last_active_at: null,
    ...p,
  };
}

describe("TeamPulse", () => {
  it("показывает только менеджеров со сделками, больших — первыми", () => {
    render(
      <TeamPulse
        managers={[
          row({ name: "Кирилл", in_work: 152, comments: 7, stage_moves: 3, tasks_overdue: 72, no_next_step: 65 }),
          row({ name: "Аркадий", in_work: 0 }),
          row({ name: "Дмитрий", in_work: 187, comments: 39, stage_moves: 14, tasks_overdue: 84, no_next_step: 53 }),
        ]}
      />,
    );
    const cards = screen.getAllByRole("article");
    expect(cards.map((c) => within(c).getByRole("heading", { level: 2 }).textContent)).toEqual([
      "Дмитрий",
      "Кирилл",
    ]);
    const d = within(cards[0]);
    expect(d.getByText("187 в работе")).toBeInTheDocument();
    expect(d.getByText("39")).toBeInTheDocument();
    expect(d.getByText("84")).toBeInTheDocument();
    expect(d.getByText("53")).toBeInTheDocument();
  });

  it("ничего не рисует, если сделок нет ни у кого", () => {
    const { container } = render(<TeamPulse managers={[row({ name: "Аркадий" })]} />);
    expect(container).toBeEmptyDOMElement();
  });
});
