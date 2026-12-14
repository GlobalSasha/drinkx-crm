import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { LeadOut } from "@/lib/types";
import { LeadInfoBlock } from "./LeadInfoBlock";

const { meMock } = vi.hoisted(() => ({ meMock: vi.fn() }));

vi.mock("@/lib/hooks/use-products", () => ({ useProducts: () => ({ data: [] }) }));
vi.mock("@/lib/hooks/use-lead-v2", () => ({
  useUpdateDealFields: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));
vi.mock("@/lib/hooks/use-lead", () => ({
  useUpdateLead: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));
vi.mock("@/lib/hooks/use-me", () => ({ useMe: () => meMock() }));
vi.mock("@/lib/hooks/use-pipelines", () => ({ usePipelines: () => ({ data: [] }) }));
vi.mock("@/lib/hooks/use-users", () => ({
  useUsers: () => ({ data: { items: [{ id: "u3", name: "Влада", email: "v@x.ru", role: "manager" }] } }),
}));
vi.mock("@/lib/hooks/use-lead-participants", () => ({
  useLeadParticipants: () => ({ data: [{ user_id: "u2", name: "Антон", added_at: "" }] }),
  useAddParticipant: () => ({ mutate: vi.fn(), isPending: false }),
  useRemoveParticipant: () => ({ mutate: vi.fn(), isPending: false }),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("./EnrichmentControl", () => ({ EnrichmentControl: () => null }));
vi.mock("@/components/lead-card/PipelineMoveModal", () => ({ PipelineMoveModal: () => null }));

const lead = { id: "l1", assigned_to: "u1" } as LeadOut;

describe("LeadInfoBlock — участники", () => {
  afterEach(cleanup);

  it("ответственный видит список, «Добавить» и не видит «Выйти из лида»", () => {
    meMock.mockReturnValue({ data: { id: "u1", role: "manager" } });
    render(<LeadInfoBlock lead={lead} />);
    expect(screen.getByText("Антон")).toBeTruthy();
    expect(screen.getByText("Добавить")).toBeTruthy();
    expect(screen.queryByText("Выйти из лида")).toBeNull();
  });

  it("участник видит «Выйти из лида» и не видит «Добавить»", () => {
    meMock.mockReturnValue({ data: { id: "u2", role: "manager" } });
    render(<LeadInfoBlock lead={lead} readOnly />);
    expect(screen.getByText("Выйти из лида")).toBeTruthy();
    expect(screen.queryByText("Добавить")).toBeNull();
  });
});
