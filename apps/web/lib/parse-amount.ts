/** Сумма, как её набирают люди: «2 400 000», «1500,50», «300 ₽».
 *  `null` — это не сумма (буквы, минус, пусто). */
export function parseAmount(text: string): number | null {
  const clean = text.replace(/[\s₽]+/g, "").replace(",", ".");
  if (!/^\d+(\.\d*)?$/.test(clean)) return null;
  return Number(clean);
}
