import { expect, it } from "vitest";
import { gateViolationText } from "./gate";

it("known codes read in Russian, unknown ones keep the server message", () => {
  const text = (code: string) => gateViolationText({ code, message: "Server text", hard: false });
  expect(text("economic_buyer_required")).toBe("Не указан контакт, который принимает решение о покупке");
  expect(text("stage_wrong_pipeline")).toBe("Этот этап из другой воронки");
  expect(text("something_new")).toBe("Server text");
  expect(text("toString")).toBe("Server text");
});
