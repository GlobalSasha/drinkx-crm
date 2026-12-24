import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

// Кнопка из левой колонки переключает вкладку справа. Кнопка стоит ниже, чем
// начинается вкладка, поэтому без прокрутки нажатие выглядит как «ничего не
// произошло».

const { data } = vi.hoisted(() => ({
  data: {
    "/auth/me": { id: "a1", role: "admin" },
    "/leads/l1": { id: "l1", company_name: "Тест", stage_id: "s1", assigned_to: "a1" },
    "/pipelines": [
      { id: "p1", stages: [{ id: "s1", name: "Новый", position: 0, gate_criteria_json: [] }] },
    ],
    "/users": { items: [] },
  } as Record<string, unknown>,
}));
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/leads/l1",
}));
vi.mock("@/lib/api-client", async (original) => ({
  ...(await original<typeof import("@/lib/api-client")>()),
  api: {
    get: (path: string) =>
      path in data ? Promise.resolve(data[path]) : new Promise(() => {}),
  },
}));
vi.mock("./LeadCardHeader", () => ({ LeadCardHeader: () => null }));
vi.mock("./MobileActionBar", () => ({ MobileActionBar: () => null }));
vi.mock("./feed/UnifiedFeed", () => ({ UnifiedFeed: () => <div>лента</div> }));
vi.mock("./ContactsTab", () => ({ ContactsTab: () => <div>список контактов</div> }));
vi.mock("./LeadLeftColumn", () => ({
  LeadLeftColumn: ({ onOpenTab }: { onOpenTab: (tab: string) => void }) => (
    <button onClick={() => onOpenTab("contacts")}>Все контакты</button>
  ),
}));
import { LeadCard } from "./LeadCard";

describe("LeadCard — вкладка, открытая из левой колонки", () => {
  const original = Element.prototype.scrollIntoView;
  afterEach(() => { Element.prototype.scrollIntoView = original; });

  it("«Все контакты» открывает вкладку и прокручивает к ней", async () => {
    const scrolled: Element[] = [];
    Element.prototype.scrollIntoView = function () { scrolled.push(this); };
    render(
      <QueryClientProvider client={new QueryClient()}>
        <LeadCard leadId="l1" />
      </QueryClientProvider>,
    );
    fireEvent.click(await screen.findByText("Все контакты"));
    expect(screen.getByText("список контактов")).toBeInTheDocument();
    expect(scrolled).toHaveLength(1);
    expect(scrolled[0]).toContainElement(screen.getByRole("tablist"));
  });
});
