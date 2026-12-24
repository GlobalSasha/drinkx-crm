import { useErrorToast } from "@/lib/store/error-toast";

/**
 * Открыть файл, ссылку на который ещё надо спросить у сервера.
 *
 * Safari пускает новую вкладку только прямо из нажатия: `window.open` после
 * ожидания сервера он молча глушит. Поэтому вкладку открываем сразу, а
 * адрес подставляем, когда он пришёл.
 */
export async function openFileInNewTab(getUrl: () => Promise<string>): Promise<void> {
  // Без «noopener» в параметрах: с ним браузер не вернёт вкладку.
  const tab = window.open("", "_blank");
  if (!tab) {
    useErrorToast
      .getState()
      .show("Браузер не дал открыть файл. Разрешите всплывающие окна для CRM.");
    return;
  }
  tab.opener = null;
  try {
    tab.location.href = await getUrl();
  } catch {
    // Причину показывает общее окно ErrorToast.
    tab.close();
  }
}
