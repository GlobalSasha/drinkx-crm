import type { GateViolationOut } from "./types";

/** Коды из `app/automation/stage_change.py`: сервер пишет их по-английски. */
const TEXTS = new Map([
  ["economic_buyer_required", "Не указан контакт, который принимает решение о покупке"],
  ["stage_wrong_pipeline", "Этот этап из другой воронки"],
]);

/** Почему этап не пустил; незнакомый код — текстом сервера. */
export function gateViolationText(violation: GateViolationOut): string {
  return TEXTS.get(violation.code) ?? violation.message;
}
