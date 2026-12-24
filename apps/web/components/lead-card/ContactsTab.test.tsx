import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ContactOut, LeadOut } from "@/lib/types";
import { ContactsTab } from "./ContactsTab";
import { needsCheck } from "./contact-view";

const { data, verify, setPrimary } = vi.hoisted(() => ({
  data: vi.fn(),
  verify: vi.fn(),
  setPrimary: vi.fn(),
}));
vi.mock("@/lib/hooks/use-contacts", () => ({
  useContacts: () => ({ data: data(), isLoading: false }),
  useVerifyContact: () => ({ mutate: verify }),
}));
vi.mock("@/lib/hooks/use-lead", () => ({
  useSetPrimaryContact: () => ({ mutate: setPrimary }),
}));
vi.mock("./ContactEditModal", () => ({
  ContactEditModal: ({ contact }: { contact: ContactOut | null }) => (
    <div>окно: {contact?.name ?? "новый"}</div>
  ),
}));

const contact = (over: Partial<ContactOut>) =>
  ({ id: "c", name: "Имя", source: "manual", confidence: "medium", verified_status: "verified", ...over }) as ContactOut;
const lead = { id: "l1", primary_contact_id: "b" } as unknown as LeadOut;

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("needsCheck", () => {
  it("ручному контакту верим, пока менеджер сам не выбрал «Не проверен»", () => {
    expect(needsCheck(contact({ verified_status: "to_verify" }))).toBe(false);
    expect(needsCheck(contact({ verified_status: "to_verify", confidence: "low" }))).toBe(true);
  });
  it("найденное ИИ и другими источниками — проверять", () => {
    expect(needsCheck(contact({ source: "research", verified_status: "to_verify" }))).toBe(true);
    expect(needsCheck(contact({ source: "research" }))).toBe(false);
  });
});

describe("ContactsTab", () => {
  it("основной контакт первым, счётчик проверки — без ручных", () => {
    data.mockReturnValue([
      contact({ id: "a", name: "Антон", verified_status: "to_verify" }),
      contact({ id: "b", name: "Белла", phone: "+7900" }),
      contact({ id: "c", name: "Вера", source: "research", verified_status: "to_verify" }),
    ]);
    render(<ContactsTab lead={lead} />);
    expect(screen.getAllByRole("listitem")[0].textContent).toContain("Белла");
    expect(screen.getByText("3 контакта · 1 нужно проверить")).toBeTruthy();
    expect(screen.getAllByText("Проверить")).toHaveLength(1);
    expect(screen.getByText("+7900").closest("a")?.getAttribute("href")).toBe("tel:+7900");
  });

  it("имя и «Добавить телефон или почту» открывают правку", () => {
    data.mockReturnValue([contact({ id: "a", name: "Антон" })]);
    render(<ContactsTab lead={lead} />);
    fireEvent.click(screen.getByText("Добавить телефон или почту"));
    expect(screen.getByText("окно: Антон")).toBeTruthy();
  });

  it("меню «⋯»: сделать основным и отметить проверенным", async () => {
    const user = userEvent.setup();
    data.mockReturnValue([contact({ id: "c", name: "Вера", source: "research", verified_status: "to_verify" })]);
    render(<ContactsTab lead={lead} />);
    await user.click(screen.getByLabelText("Действия: Вера"));
    await user.click(screen.getByText("Сделать основным"));
    expect(setPrimary).toHaveBeenCalledWith("c");
    await user.click(screen.getByLabelText("Действия: Вера"));
    await user.click(screen.getByText("Отметить проверенным"));
    expect(verify).toHaveBeenCalledWith("c");
  });
});
