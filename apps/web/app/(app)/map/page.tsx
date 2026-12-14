"use client";

// Раздел «Карта»: все материалы рынка в одном месте — карта России, 3D-карта
// РФ и СНГ, мировая карта, галерея аналогов и отчёты. Сами страницы — статический
// сайт /karta/ (репозиторий DrinkX-Market-Research), на сервере он лежит в
// /var/www/drinkx-map и отдаётся nginx'ом под тем же входом, что и CRM.
// Фрейм открывает его напрямую: ссылки между отчётами и картами работают как
// на сайте, а собственное меню сайта во фрейме скрыто (класс `embedded`).
//
// Высота на телефоне: экран − липкая шапка приложения (~67px) − нижняя панель
// (~61px) ≈ 8rem. `<main>` в AppShell получает pb-24 под фиксированную нижнюю
// панель — здесь этот отступ не нужен, поэтому гасим его -mb-24.

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";

import { SegmentedControl } from "@/components/ui/SegmentedControl";

const VIEWS = [
  { value: "ru", label: "Россия", src: "/karta/karta-rf.html" },
  // На телефоне короче: все пять вкладок помещаются в 375px без прокрутки.
  { value: "3d", label: "3D РФ и СНГ", short: "3D", src: "/karta/karta-3d/index.html" },
  { value: "world", label: "Мир", src: "/karta/karta.html" },
  { value: "analogs", label: "Аналоги", src: "/karta/galereya.html" },
  { value: "reports", label: "Отчёты", src: "/karta/otchety/index.html" },
] as const;

export default function MapPage() {
  return (
    <Suspense fallback={null}>
      <MapMaterials />
    </Suspense>
  );
}

function MapMaterials() {
  const params = useSearchParams();
  const current = VIEWS.find((v) => v.value === params.get("v")) ?? VIEWS[0];

  // history.replaceState, а не router.replace: Next 15 сам обновляет
  // useSearchParams, вкладка меняется сразу, без запроса к серверу.
  const select = (value: string) => {
    window.history.replaceState(null, "", value === "ru" ? "/map" : `/map?v=${value}`);
  };

  return (
    <div className="flex flex-col h-[calc(100dvh-8rem)] -mb-24 md:mb-0 md:h-dvh">
      <div className="shrink-0 overflow-x-auto whitespace-nowrap [scrollbar-width:none] border-b border-brand-border bg-white px-4 py-2 md:px-6">
        <SegmentedControl
          ariaLabel="Материалы рынка"
          options={VIEWS.map((v) => ({
            value: v.value,
            label:
              "short" in v ? (
                <>
                  <span className="md:hidden">{v.short}</span>
                  <span className="hidden md:inline">{v.label}</span>
                </>
              ) : (
                v.label
              ),
          }))}
          value={current.value}
          onChange={select}
        />
      </div>
      <iframe
        key={current.value}
        src={current.src}
        title={`Материалы рынка: ${current.label}`}
        className="block w-full min-h-0 flex-1 border-0"
      />
    </div>
  );
}
