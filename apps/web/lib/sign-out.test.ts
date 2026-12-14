import { beforeEach, describe, expect, it, vi } from "vitest";
import { QueryClient } from "@tanstack/react-query";

const calls: string[] = [];
const disablePush = vi.fn(async () => {
  calls.push("disablePush");
});
const signOut = vi.fn(async () => {
  calls.push("signOut");
});

vi.mock("@/lib/push", () => ({ disablePush: () => disablePush() }));
vi.mock("@/lib/supabase/browser", () => ({
  getSupabaseBrowserClient: () => ({ auth: { signOut: () => signOut() } }),
}));

import { signOutEverywhere } from "./sign-out";

function clientWithData() {
  const client = new QueryClient();
  client.setQueryData(["me"], { id: "u1", name: "Александр" });
  client.setQueryData(["leads"], [{ id: "l1" }]);
  const clear = client.clear.bind(client);
  vi.spyOn(client, "clear").mockImplementation(() => {
    calls.push("clear");
    clear();
  });
  return client;
}

beforeEach(() => {
  calls.length = 0;
  disablePush.mockClear();
  signOut.mockClear();
});

describe("signOutEverywhere (план 028, BUG-05)", () => {
  it("снимает push, выходит и очищает кэш — в этом порядке", async () => {
    const client = clientWithData();
    await signOutEverywhere(client);
    expect(calls).toEqual(["disablePush", "signOut", "clear"]);
    expect(client.getQueryData(["me"])).toBeUndefined();
    expect(client.getQueryData(["leads"])).toBeUndefined();
  });

  it("сбой отписки от push не мешает выйти", async () => {
    disablePush.mockRejectedValueOnce(new Error("403"));
    const client = clientWithData();
    await signOutEverywhere(client);
    expect(signOut).toHaveBeenCalledTimes(1);
    expect(client.getQueryData(["me"])).toBeUndefined();
  });

  it("кэш очищается, даже если выход из Supabase упал", async () => {
    signOut.mockRejectedValueOnce(new Error("network"));
    const client = clientWithData();
    await expect(signOutEverywhere(client)).rejects.toThrow("network");
    expect(client.getQueryData(["me"])).toBeUndefined();
  });
});
