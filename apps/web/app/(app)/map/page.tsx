// Карта дистрибьюторов и конкурентов внутри CRM, с сайдбаром. Сама карта —
// готовый HTML из app/map-embed; у неё своя шапка, поэтому PageHeader нет.
// Высота на телефоне: экран − липкая шапка приложения (~67px) − нижняя панель
// (~61px) ≈ 8rem. `<main>` в AppShell получает pb-24 под фиксированную нижнюю
// панель — для карты этот отступ не нужен, поэтому гасим его -mb-24.
export default function MapPage() {
  return (
    <iframe
      src="/map-embed"
      title="Карта дистрибьюторов и конкурентов"
      className="block w-full border-0 h-[calc(100dvh-8rem)] -mb-24 md:mb-0 md:h-dvh"
    />
  );
}
