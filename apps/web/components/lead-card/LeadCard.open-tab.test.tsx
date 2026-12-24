import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

// Кнопка из левой колонки переключает вкладку справа. Кнопка стоит ниже, чем
// начинается вкладка, поэтому без прокрутки нажатие выглядит как «ничего не
// произошло».

const { data, nav, post } = vi.hoisted(() => ({
  nav: { search: "" },
  post: vi.fn(),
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
  useSearchParams: () => new URLSearchParams(nav.search),
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/leads/l1",
}));
vi.mock("@/lib/api-client", async (original) => ({
  ...(await original<typeof import("@/lib/api-client")>()),
  api: {
    get: (path: string) =>
      path in data ? Promise.resolve(data[path]) : new Promise(() => {}),
    post,
  },
}));
vi.mock("./LeadCardHeader", () => ({
  LeadCardHeader: ({ onReturnToPool }: { onReturnToPool: () => void }) => (
    <button onClick={onReturnToPool}>Вернуть в базу</button>
  ),
}));
vi.mock("./MobileActionBar", () => ({ MobileActionBar: () => null }));
vi.mock("./feed/UnifiedFeed", () => ({ UnifiedFeed: () => <div>лента</div> }));
vi.mock("./TasksTab", () => ({ TasksTab: () => <div>список задач</div> }));
vi.mock("./ContactsTab", () => ({ ContactsTab: () => <div>список контактов</div> }));
vi.mock("./LeadLeftColumn", () => ({
  LeadLeftColumn: ({ onOpenTab }: { onOpenTab: (tab: string) => void }) => (
    <button onClick={() => onOpenTab("contacts")}>Все контакты</button>
  ),
}));
import { LeadCard } from "./LeadCard";

const card = (client: QueryClient) => (
  <QueryClientProvider client={client}>
    <LeadCard leadId="l1" />
  </QueryClientProvider>
);

describe("LeadCard — вкладка, открытая из левой колонки", () => {
  const original = Element.prototype.scrollIntoView;
  afterEach(() => {
    Element.prototype.scrollIntoView = original;
    nav.search = "";
    window.history.replaceState(null, "", "/");
  });

  it("«Все контакты» открывает вкладку и прокручивает к ней", async () => {
    const scrolled: Element[] = [];
    Element.prototype.scrollIntoView = function () { scrolled.push(this); };
    render(card(new QueryClient()));
    fireEvent.click(await screen.findByText("Все контакты"));
    expect(screen.getByText("список контактов")).toBeInTheDocument();
    expect(scrolled).toHaveLength(1);
    expect(scrolled[0]).toContainElement(screen.getByRole("tablist"));
  });

  // Напоминание и поиск ведут на ?tab=tasks того же лида: карточка уже
  // открыта и заново не монтируется.
  it("ссылка на вкладку срабатывает в уже открытой карточке, и повторно тоже", async () => {
    const scrolled: Element[] = [];
    Element.prototype.scrollIntoView = function () { scrolled.push(this); };
    const client = new QueryClient();
    const view = render(card(client));
    expect(await screen.findByText("лента")).toBeInTheDocument();
    expect(scrolled).toHaveLength(0);

    const follow = () => {
      window.history.replaceState(null, "", "/leads/l1?tab=tasks");
      nav.search = "tab=tasks";
      view.rerender(card(client));
    };
    follow();
    expect(await screen.findByText("список задач")).toBeInTheDocument();
    expect(scrolled.length).toBeGreaterThan(0);
    // Метка снята с адреса, иначе та же ссылка второй раз ничего бы не изменила.
    expect(window.location.search).toBe("");

    nav.search = "";
    view.rerender(card(client));
    expect(screen.getByText("список задач")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Все контакты"));
    expect(screen.getByText("список контактов")).toBeInTheDocument();
    follow();
    expect(await screen.findByText("список задач")).toBeInTheDocument();
  });

  it("карточка, открытая по ссылке на вкладку, прокручивает к ней", async () => {
    const scrolled: Element[] = [];
    Element.prototype.scrollIntoView = function () { scrolled.push(this); };
    nav.search = "tab=tasks";
    render(card(new QueryClient()));
    expect(await screen.findByText("список задач")).toBeInTheDocument();
    expect(scrolled.length).toBeGreaterThan(0);
  });

  it("«Вернуть в базу»: при отказе сервера видно сообщение", async () => {
    post.mockRejectedValueOnce(new Error("500"));
    render(card(new QueryClient()));
    fireEvent.click(await screen.findByText("Вернуть в базу"));
    expect(await screen.findByText(/Не удалось вернуть лид в базу/)).toBeInTheDocument();
  });
});
