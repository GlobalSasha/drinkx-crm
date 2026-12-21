import { readFile } from "node:fs/promises";
import path from "node:path";
import { denyUnlessCrmMember, htmlResponse } from "@/lib/crm-page-access";

// Дилерская матрица AeroMilk — готовый самодостаточный HTML (dealer-matrix.html
// из ~/Sales Drinkx, бриф docs/dealer-matrix-crm.md там же), лежит рядом как есть.
// Устроена как КП (app/embed/kp/route.ts): route handler без расширения в
// пути, вне (app). Раздел /dealer-matrix с меню (app/(app)/dealer-matrix)
// показывает её фреймом.
//
// Открыта всем участникам CRM, как и /kp: менеджеры видят маржу и в КП.
const MATRIX_HTML = path.join(process.cwd(), "app/embed/dealer-matrix/dealer-matrix.html");

export const dynamic = "force-dynamic";

export async function GET() {
  const denied = await denyUnlessCrmMember("/dealer-matrix");
  if (denied) return denied;
  return htmlResponse(await readFile(MATRIX_HTML, "utf8"));
}
