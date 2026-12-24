import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

// Руководство обязано совпадать с тем, что человек реально может сделать.
// Каждая проверка ниже закрывает конкретное расхождение, найденное 21.09.2026
// при сверке страницы с кодом — чтобы правку нельзя было молча откатить.

const { meMock } = vi.hoisted(() => ({ meMock: vi.fn() }));
vi.mock("@/lib/hooks/use-me", () => ({
  useMe: () => meMock(),
}));

// Воронка как в бою: своя, не шаблон из pipelines/models.py. Гайд обязан
// показывать именно её этапы — в декабре 2026 он показывал шаблон.
const STAGE_NAMES = [
  "Не отвечает", "Первый контакт", "Квалификация", "Презентация",
  "Согласование", "Пилот", "КП отправлено", "Думают", "Договор_счет_оплата",
  "Выиграно", "Отказ",
];
const PIPELINE = {
  id: "p-1",
  name: "B2B",
  stages: STAGE_NAMES.map((name, position) => ({
    id: `s-${position}`,
    name,
    position,
    is_won: name === "Выиграно",
    is_lost: name === "Отказ",
  })),
};
vi.mock("@/lib/hooks/use-pipelines", () => ({
  usePipelines: () => ({ data: [PIPELINE] }),
}));

import GuidePage from "./page";

function renderAs(role: "manager" | "head" | "admin") {
  meMock.mockReturnValue({
    data: { id: "me-1", role, workspace: { default_pipeline_id: "p-1" } },
  });
  render(<GuidePage />);
}

/** Весь видимый текст страницы одной строкой — руководство это проза, а не виджеты. */
function pageText(): string {
  return document.body.textContent ?? "";
}

describe("Руководство — версия менеджера", () => {
  afterEach(() => {
    meMock.mockReset();
    document.body.innerHTML = "";
  });

  it("поясняет самостоятельный выбор только после выдачи доступа", () => {
    renderAs("manager");
    const text = pageText();

    expect(text).toContain("включил вам доступ к базе лидов в настройках команды");
    expect(text).toContain("взять её себе");
    expect(text).toContain("Новых клиентов раздаёт руководитель");
  });

  it("оставляет возврат лида — вернуть менеджер по-прежнему может", () => {
    // Асимметрия намеренная: unclaim открыт владельцу лида.
    renderAs("manager");
    expect(pageText()).toContain("Вернуть в базу");
  });

  it("называет этап, на котором реально срабатывает гейт", () => {
    // economic_buyer_gate_position: первый незакрывающий этап со словом
    // «договор». На позиции 6 здесь «КП отправлено» — гейта там нет.
    //
    // Проверяем саму фразу, а не просто наличие названия: название
    // встречается ещё и в списке этапов.
    renderAs("manager");
    const text = pageText();

    expect(text).toContain("Начиная с этапа «Договор_счет_оплата» система попросит");
    expect(text).not.toContain("Начиная с этапа «КП отправлено»");
    expect(text).not.toContain("Договор / пилот");
  });

  it("показывает этапы настоящей воронки, а не шаблона", () => {
    renderAs("manager");
    const text = pageText();

    expect(text).toContain("Не отвечает");
    expect(text).toContain("Первый контакт");
    expect(text).not.toContain("Multi-stakeholder");
  });

  it("не обещает запрет там, где гейт мягкий", () => {
    // Гейт объявлен hard=False — он всегда пропускает, спросив причину.
    renderAs("manager");
    expect(pageText()).toContain("спросит причину");
  });

  it("предупреждает, что две таблицы прогноза ему не покажут", () => {
    // /leads/utm-stats и /leads/stage-dwell закрыты require_admin_or_head.
    renderAs("manager");
    const text = pageText();

    expect(text).toContain("только по вашим сделкам");
    expect(text).toContain("показываются только руководителю");
  });

  it("не описывает почту в «Мессенджерах» — её там нет", () => {
    // /triage — Telegram, MAX, звонки. Ручной разбор писем отключён в Sprint 3.7.
    renderAs("manager");
    expect(pageText()).not.toContain("Почта, Telegram, MAX, звонки");
  });
});

describe("Руководство — версия руководителя", () => {
  afterEach(() => {
    meMock.mockReset();
    document.body.innerHTML = "";
  });

  it("открывается сразу на версии руководителя", () => {
    renderAs("head");
    expect(pageText()).toContain("Как вести команду");
  });

  it("не обещает сценарии прогноза — их нет ни в API, ни на странице", () => {
    // Домен quotas — только models.py, ни роутеров, ни блока сценариев.
    renderAs("head");
    expect(pageText()).not.toContain("сценари");
  });

  it("показывает руководителю обе таблицы прогноза", () => {
    renderAs("head");
    const text = pageText();

    expect(text).toContain("Каналы привлечения");
    expect(text).toContain("Где застревают сделки");
  });

  it("админ видит версию руководителя, а не менеджера", () => {
    renderAs("admin");
    expect(pageText()).toContain("Как вести команду");
  });
});

describe("Руководство — проекты", () => {
  afterEach(() => {
    meMock.mockReset();
    document.body.innerHTML = "";
  });

  it.each(["manager", "head"] as const)("%s: есть раздел и пункт в оглавлении", (role) => {
    renderAs(role);
    expect(document.querySelector("section#projects")).not.toBeNull();
    expect(document.querySelector('a[href="#projects"]')).not.toBeNull();
  });

  it("говорит, что при незавершённом проекте передача не сбрасывает этап", () => {
    renderAs("manager");
    expect(pageText()).toContain("Пока у лида есть незавершённый проект, этап при передаче не меняется");
  });

  it("руководитель: лид с незавершённым проектом не застрял", () => {
    renderAs("head");
    expect(pageText()).toContain("Лиды на первом этапе воронки и с незавершённым проектом");
    expect(pageText()).toContain("нет ни открытой задачи, ни незавершённого проекта");
    expect(pageText()).toContain("не попадает в «Застряло», «Устаревает» и «Сделки без следующего шага»");
  });
});

describe("Руководство — сводка «Главное за ноябрь и декабрь»", () => {
  afterEach(() => {
    meMock.mockReset();
    document.body.innerHTML = "";
  });

  it.each(["manager", "head"] as const)("все ссылки ведут в раздел той же версии: %s", (role) => {
    renderAs(role);
    expect(pageText()).toContain("Главное за ноябрь и декабрь");
    const card = screen.getByText("Главное за ноябрь и декабрь").closest(".rounded-card")!;
    const ids = Array.from(card.querySelectorAll("a")).map((a) => a.getAttribute("href")!.slice(1));
    expect(ids.length).toBeGreaterThan(0);
    expect(ids.filter((id) => !document.getElementById(id))).toEqual([]);
  });

  it("ссылка сразу раскрывает инструкцию", () => {
    renderAs("manager");
    fireEvent.click(screen.getByRole("link", { name: "Дубли в воронке" }));
    expect(document.getElementById("duplicates")).toHaveAttribute("open");
  });
});

describe("Руководство — корзина лидов", () => {
  afterEach(() => {
    meMock.mockReset();
    window.history.replaceState(null, "", "/");
    document.body.innerHTML = "";
  });

  it.each(["manager", "head"] as const)("%s: написано, как вернуть лид, ссылка на раздел раскрывает инструкцию", async (role) => {
    // Так сюда приходят из истории версий: /guide#trash.
    window.history.replaceState(null, "", "/#trash");
    renderAs(role);
    expect(document.getElementById("trash")?.textContent).toContain("«Настройки» → «Корзина»");
    await waitFor(() => expect(document.getElementById("trash")).toHaveAttribute("open"));
    expect(pageText()).not.toContain("Открыть корзину в CRM пока нельзя");
    expect(pageText()).not.toContain("вернуть может администратор");
  });
});
