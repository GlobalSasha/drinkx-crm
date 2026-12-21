// Готовая HTML-страница (КП, дилерская матрица) внутри CRM: слева меню,
// справа фрейм на весь рабочий экран. Сами файлы отдают app/embed/*/route.ts.
//
// Высота — как у «Карты» (app/(app)/map): на телефоне экран минус шапка и
// нижняя панель (≈8rem), а отступ pb-24 у <main> под панель здесь гасим.
export function EmbeddedPage({ src, title }: { src: string; title: string }) {
  return (
    <div className="flex flex-col h-[calc(100dvh-8rem)] -mb-24 md:mb-0 md:h-dvh">
      <iframe
        src={src}
        title={title}
        // «Скопировать КП» пишет в буфер обмена из фрейма.
        allow="clipboard-write"
        className="block w-full min-h-0 flex-1 border-0"
      />
    </div>
  );
}
