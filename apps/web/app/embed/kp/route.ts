import { readFile } from "node:fs/promises";
import path from "node:path";
import { denyUnlessCrmMember, htmlResponse } from "@/lib/crm-page-access";

// Конфигуратор КП — готовый самодостаточный HTML из репозитория
// drinkx-sales-configurator (dist/kp.html), лежит рядом как есть.
//
// Почему route handler, а не public/kp.html: middleware пропускает без входа
// любой путь с расширением, а в файле видны себестоимость и прибыль. У
// /embed/kp расширения нет, поэтому сюда доходит только вошедший. Сам раздел
// /kp — страница CRM с меню (app/(app)/kp), этот файл она показывает фреймом.
//
// Путь собран из литералов от process.cwd(): так сборка standalone видит
// файл и кладёт его в образ.
const KP_HTML = path.join(process.cwd(), "app/embed/kp/kp.html");

export const dynamic = "force-dynamic";

export async function GET() {
  // Открыт любому участнику CRM; кто вошёл через Google, но не приглашён, —
  // нет (план 028, BUG-02). Подробности — lib/crm-page-access.ts.
  // После входа возвращаем в раздел /kp, а не на голый фрейм.
  const denied = await denyUnlessCrmMember("/kp");
  if (denied) return denied;
  return htmlResponse(await readFile(KP_HTML, "utf8"));
}
