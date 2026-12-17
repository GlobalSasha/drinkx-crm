import { readFile } from "node:fs/promises";
import path from "node:path";
import { denyUnlessCrmMember, htmlResponse } from "@/lib/crm-page-access";

// Дилерская матрица AeroMilk — готовый самодостаточный HTML (dealer-matrix.html
// из ~/Sales Drinkx, бриф docs/dealer-matrix-crm.md там же), лежит рядом как есть.
// Устроена как /kp (app/kp/route.ts): route handler без расширения в пути,
// вне (app), без сайдбара.
//
// На странице закупка и маржа DrinkX по всем партнёрам — только руководству
// (admin и head). Менеджеры считают партнёрам цену в /kp.
const MATRIX_HTML = path.join(process.cwd(), "app/dealer-matrix/dealer-matrix.html");

const LEADERSHIP_ROLES = ["admin", "head"] as const;

export const dynamic = "force-dynamic";

export async function GET() {
  const denied = await denyUnlessCrmMember("/dealer-matrix", LEADERSHIP_ROLES);
  if (denied) return denied;
  return htmlResponse(await readFile(MATRIX_HTML, "utf8"));
}
