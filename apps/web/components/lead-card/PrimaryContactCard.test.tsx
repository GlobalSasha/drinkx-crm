import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { LeadOut } from "@/lib/types";
import { PrimaryContactCard } from "./PrimaryContactCard";

// «Добавить контакт» в левой карточке: видна и при уже имеющемся контакте,
// открывает окно нового контакта; участнику лида кнопка не показывается.

vi.mock("@/lib/hooks/use-contacts", () => ({
  useContacts: () => ({
    data: [{ id: "c1", name: "Вероника", verified_status: "verified" }],
    isLoading: false,
  }),
}));
vi.mock("./ContactEditModal", () => ({
  ContactEditModal: ({ contact }: { contact: unknown }) => (
    <div>{contact === null ? "окно нового контакта" : "окно правки"}</div>
  ),
}));

const lead = { id: "l1", primary_contact_id: "c1" } as unknown as LeadOut;

describe("PrimaryContactCard — добавить контакт", () => {
  afterEach(cleanup);

  it("при одном контакте есть кнопка, она открывает окно нового контакта", () => {
    render(<PrimaryContactCard lead={lead} onOpenContacts={() => {}} />);
    fireEvent.click(screen.getByText("Добавить контакт"));
    expect(screen.getByText("окно нового контакта")).toBeTruthy();
  });

  it("участник лида кнопку не видит", () => {
    render(<PrimaryContactCard lead={lead} readOnly />);
    expect(screen.queryByText("Добавить контакт")).toBeNull();
  });
});
