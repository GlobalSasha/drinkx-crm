/** Сбой загрузки не должен выглядеть как «пусто». */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AutomationOut, LeadOut } from "@/lib/types";

const { apiGet } = vi.hoisted(() => ({ apiGet: vi.fn() }));
vi.mock("@/lib/api-client", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api-client")>("@/lib/api-client");
  return { ...actual, api: { ...actual.api, get: apiGet } };
});
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("@/lib/hooks/use-me", () => ({
  useMe: () => ({ data: { id: "u1", role: "admin", workspace: {} } }),
}));

import AutomationsPage from "@/app/(app)/automations/page";
import CompaniesPage from "@/app/(app)/companies/page";
import { RunsDrawer } from "@/components/automations/RunsDrawer";
import { ContactsTab } from "@/components/lead-card/ContactsTab";
import { PrimaryContactCard } from "@/components/lead-card/PrimaryContactCard";
import { QuoteTab } from "@/components/lead-card/QuoteTab";
import { TaskFilesList } from "@/components/lead-card/TaskFilesList";
import { CatalogSection } from "@/components/settings/CatalogSection";
import { RemindersWidget } from "@/components/today/RemindersWidget";

const lead = { id: "l1", primary_contact_id: null } as unknown as LeadOut;
const EMPTY = /пока нет|пока не было|не указан|Файлов нет|Каталог пуст|Добавить напоминание/;

const SCREENS: Array<[string, ReactElement, RegExp]> = [
  ["контакты", <ContactsTab key="1" lead={lead} />, /загрузить контакты/],
  ["основной контакт", <PrimaryContactCard key="2" lead={lead} />, /загрузить контакты/],
  ["КП", <QuoteTab key="3" lead={lead} />, /загрузить КП/],
  ["файлы задачи", <TaskFilesList key="4" leadId="l1" taskId="t1" />, /загрузить файлы/],
  ["каталог", <CatalogSection key="5" />, /загрузить каталог/],
  ["напоминания", <RemindersWidget key="6" />, /загрузить напоминания/],
  ["компании", <CompaniesPage key="7" />, /загрузить компании/],
  ["автоматизации", <AutomationsPage key="8" />, /загрузить автоматизации/],
  [
    "запуски",
    <RunsDrawer key="9" automation={{ id: "a1", name: "x" } as AutomationOut} onClose={() => {}} />,
    /загрузить историю запусков/,
  ],
];

describe("сервер не ответил", () => {
  beforeEach(() => {
    apiGet.mockReset().mockRejectedValue(new Error("500"));
  });
  afterEach(cleanup);

  it.each(SCREENS)("%s: видно сбой и «Повторить», а не «пусто»", async (_name, ui, text) => {
    const client = new QueryClient({ defaultOptions: { queries: { retryDelay: 0 } } });
    render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(screen.queryByText(EMPTY)).toBeNull();

    const before = apiGet.mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Повторить" }));
    await vi.waitFor(() => expect(apiGet.mock.calls.length).toBeGreaterThan(before));
  });
});
