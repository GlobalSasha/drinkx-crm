import { describe, expect, it } from "vitest";
import { canManageLead } from "./lead-roles";

describe("canManageLead", () => {
  const lead = { assigned_to: "u1" };

  it("ответственный может", () => {
    expect(canManageLead({ id: "u1", role: "manager" }, lead)).toBe(true);
  });
  it("участник-менеджер не может", () => {
    expect(canManageLead({ id: "u2", role: "manager" }, lead)).toBe(false);
  });
  it("админ и руководитель могут для любого лида", () => {
    expect(canManageLead({ id: "u3", role: "admin" }, lead)).toBe(true);
    expect(canManageLead({ id: "u4", role: "head" }, { assigned_to: null })).toBe(true);
  });
  it("без пользователя или лида нельзя", () => {
    expect(canManageLead(undefined, lead)).toBe(false);
    expect(canManageLead({ id: "u1", role: "manager" }, null)).toBe(false);
  });
});
