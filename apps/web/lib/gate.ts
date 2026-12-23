import { ApiError } from "./api-client";
import { gateBlockDetail, type GateViolationOut } from "./types";

/** Коды из `app/automation/stage_change.py`: сервер пишет их по-английски. */
const TEXTS = new Map([
  ["economic_buyer_required", "Не указан контакт, который принимает решение о покупке"],
  ["stage_wrong_pipeline", "Этот этап из другой воронки"],
]);

/** Почему этап не пустил; незнакомый код — текстом сервера. */
export function gateViolationText(violation: GateViolationOut): string {
  return TEXTS.get(violation.code) ?? violation.message;
}

/** Что нашла проверка этапа, если отказала именно она. */
export function gateViolations(err: unknown): GateViolationOut[] | undefined {
  if (!(err instanceof ApiError) || err.status !== 409) return undefined;
  return gateBlockDetail(err.body)?.violations;
}
