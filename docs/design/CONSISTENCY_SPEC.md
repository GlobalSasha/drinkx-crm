# Единый стиль CRM: аудит и план работ

Дата аудита: 05.12.2026. Ветка `design/consistency-pass` (от `main`, коммит `00ba833`).
Эталон — `.interface-design/system.md`. Этот документ — только аудит и план: исходники не менялись.

Как проверял:

- **Код** — `grep` по `apps/web/app`, `apps/web/components`, `apps/web/lib` без тестов. Счётчики ниже — число строк с совпадением.
- **Прод** — https://crm.drinkx.tech во встроенном браузере, только просмотр. Десктоп 1440×900 (часть экранов браузер сам сузил до 1024 — помечено), телефон 375×812. На каждой странице снимал скриншот и мерил скриптом реальные размеры: высоту и скругление кнопок, размер шрифта, стили заголовков таблиц, вылезание за экран.
- **Карта** — прочитал исходник `~/Projects/DrinkX-Market-Research/DrinkX_Interactive_Map_Russia.html` (стили — строки 8–245, разметка — 247–315) и посмотрел `/map` на проде.

Напоминание по шкале шрифтов: в `tailwind.config.ts` размеры переназначены — `text-xs` = 11px, `text-sm` = 12px, `text-md` = 13px, `text-base` = 14px. Кто пишет `text-sm` по привычке, получает 12px, а не 14. Это одна из причин мелких кнопок.

---

## 1. Коротко: главные проблемы

1. **Кнопки собраны вручную почти везде.** 383 «сырых» `<button>` против 17 `<Button>`; готовый компонент подключён в 4 файлах. Главная кнопка страницы на разных экранах — 27, 31, 33, 37 и 40px высотой, текст от 11 до 14px.
2. **Таблицы: пять разных стилей заголовков** в 14 самодельных таблицах. Готовый `.type-table-header` применён в пяти файлах.
3. **Модальные окна: 15 самодельных** рядом с готовым `Modal`. Три разных скругления (24, 32px и 28px по эталону), три плотности затемнения, в двух местах размытие фона.
4. **Шапки страниц расходятся.** Заголовок `h1` — 28, 20, 18 и 16px на разных экранах; «Воронка» и «База лидов» живут в собственной белой полосе с другими отступами; у «Прогноза» и «Мессенджеров» нет иконки, у остальных есть.
5. **Фильтры, чипы и переключатели — каждый раз заново.** Чип фильтра описан локально в трёх страницах плюс вариант в «Журнале»; переключатель «По дням / По месяцам» собран вручную 9 раз, в трёх местах с запрещённой тенью `shadow-sm`. Поля поиска — 32, 35, 39 и 40px высотой.
6. **Карта (`/map`) — другой продукт по виду:** чёрные рамки, квадратные кнопки, моноширинный текст, фон в клетку, шрифты Inter и Arial (в CRM запрещены), своя шапка с логотипом поверх шапки CRM.
7. **Три видимых бага вёрстки:** подписи этапов на карточке лида наезжают друг на друга (12 этапов); на телефоне нижняя панель CRM закрывает кнопки масштаба карты; на телефоне поле поиска в «Компаниях» сжимается до трёх букв.
8. **Цвета мимо палитры:** 40 строк со стандартными цветами Tailwind (`amber`, `emerald`, `sky`, `violet`, `neutral`) — в основном мастер импорта, редактор форм, экспорт. Сырых hex в компонентах нет — тут чисто.
9. **Оранжевого слишком много в списках:** 445 названий компаний оранжевым, 50 оранжевых кнопок «Взять в работу» на одном экране. Эталон: акцент ≤ 10% экрана.
10. **Пустые состояния и загрузка — по четыре варианта каждого.** Готовый `Empty` используется в 12 файлах, рядом — голый текст, полупрозрачная карточка, своя белая карточка. «Загрузка…» простым текстом — в 27 файлах.

Отдельно: сам эталон `system.md` местами устарел и спорит с кодом (см. F-24). Его надо поправить первым, иначе исполнители будут «чинить» то, что уже верно.

Что оказалось в порядке (проверено, чинить не надо): произвольных пиксельных значений `-[13px]` в компонентах нет (остались 2 в мёртвых токенах); `transition-all` нет; сырых hex в компонентах нет; шрифт везде Manrope; горизонтальной прокрутки страницы на 375px нет ни на одном из проверенных экранов; `rounded-lg` и `rounded-xl` — законные токены; цвета этапов в `/guide` и палитра `Chart.tsx` — не трогать.

---

## 2. Находки

Серьёзность: **high** — видно сразу или ломает использование; **medium** — заметная разница между разделами; **low** — мелочь или гигиена.
«Подтверждено»: **Б** — видел в браузере на проде, **К** — проверил в коде, **Б+К** — и то, и другое.

### 2.1. CRM

| ID | Раздел | Файл:строка | Что не так | Что говорит system.md | Важность | Чем подтверждено | Статус |
|---|---|---|---|---|---|---|---|
| F-01 | Все | `app/(app)/automations/page.tsx:73`, `tasks/page.tsx:393`, `team/page.tsx:112`, `forms/page.tsx:103`, `settings/profile/page.tsx:209`, `components/pipeline/PipelineHeader.tsx:113`, `components/leads-pool/PoolRow.tsx:135` | Главная кнопка страницы разной высоты и с разным текстом: «Новая автоматизация» 27px (11/600), «Новая задача» 31px (13/500), «Пригласить», «Новая форма», «Сохранить» 33px (12/600), «+ Лид» 37px (14/600), кнопки `/today` и `/leads-pool` 40px. Всего 383 `<button>` против 17 `<Button>` | «Сначала `components/ui/*`… руками ничего не перекатывать»; кнопка — `type-button` 13/600 | high | Замер в браузере на каждой странице; `grep '<button'` = 383, `'<Button'` = 17 | Б+К |
| F-02 | Все | `lib/design-system.ts:68-71`, `components/ui/Button.tsx:36-48` | В токенах кнопок стоит `font-medium`, и он перебивает `type-button` (600): кнопка с `C.button.primary type-button` рисуется весом 500. Нажатие `active:scale-[0.98]` в 17 строках (11 файлов) вместо 0.96. `duration-300` в 37 строках (28 файлов). У кнопок в `team/page.tsx:112`, `automations/page.tsx:73`, `settings/profile/page.tsx:209` нет кольца фокуса; у последней наведение через `hover:opacity-90` | Нажатие `active:scale-[0.96]`; длительности < 300мс; фокус `C.focusRing` обязателен | medium | Замер: `/tasks` 13px/500; `grep` | Б+К |
| F-03 | Шапки | `companies/[id]/page.tsx:163` (18px), `team/[user_id]/page.tsx:115` (20px), `settings/profile/page.tsx:103` (16px), `components/pipeline/PipelineHeader.tsx:95-99`, `leads-pool/page.tsx:344`, `forecast/page.tsx:49`, `triage/page.tsx:8` | Заголовок `h1` четырёх размеров. «Воронка» и «База лидов» — в белой полосе, заголовок на 16–19px от верха вместо 32px. У «Прогноза» и «Мессенджеров» нет иконки слева, у 10 других страниц есть | Один стиль заголовка — `type-page-title`; `PageHeader` — «единая шапка каждого экрана» (комментарий в `PageHeader.tsx`) | high | Замер `h1` на каждой странице; `team/[user_id]` — только код | Б+К |
| F-04 | Таблицы | `forecast/page.tsx:155,229` (12/600, капс, разрядка 0.48px); `components/team/WorkloadTable.tsx:31` (11/600 без капса); `forms/page.tsx:329` (11/500, моно, капс); `audit/page.tsx:240`, `components/settings/TeamSection.tsx:150`, `PipelinesSection.tsx:158` (11/600, моно, капс); `components/automations/AutomationsTable.tsx:30`, `components/settings/TemplatesSection.tsx:117`, `components/today/InflowCard.tsx:281` (`font-semibold` без роли) | Пять разных стилей заголовков таблиц. По эталону — 11/600/капс/разрядка 0.66px, как в «Базе лидов», «Компаниях», «Задачах» | «Заголовки — `.type-table-header`» | high | Замер `th` в браузере: 5 разных наборов | Б+К |
| F-05 | /companies | `companies/page.tsx:235` | Таблица лежит прямо на кремовом фоне, без белой карточки; в «Формах», «Журнале», «Базе лидов», «Команде» таблица в карточке | Поверхности — белые карточки `rounded-card` | medium | Скриншот `/companies` 1440 | Б |
| F-06 | Окна | `components/ui/Modal.tsx:86` (`rounded-3xl` = 24px); самодельные: `forms/page.tsx:385-393` (без тени, `p-5`), `components/pipeline/CreateLeadModal.tsx:117`, `SprintModal.tsx:122` (с `backdrop-blur-sm`), `components/settings/TeamSection.tsx:446,567`, `PipelinesSection.tsx:326`, `PipelineEditor.tsx:233`, `CustomFieldsSection.tsx:249`, `TemplatesSection.tsx:275`, `components/forms/FormEditor.tsx:268`, `components/automations/AutomationEditor.tsx:274`, `components/import/ImportWizard.tsx:81`, `components/export/AIBulkUpdateModal.tsx:112`, `components/companies/CompanyMergeModal.tsx:57`, `components/search/GlobalSearch.tsx:87-91` | 15 самодельных окон рядом с `Modal`. Скругление: 24px у `Modal`, 32px у самодельных; по эталону 28px. Затемнение `black/20`, `/30`, `/40`. Сам `Modal` тоже не по эталону | Оверлеи — `rounded-xl` (28px) + `shadow-overlay`; `backdropIn` 150мс | high | `grep 'fixed inset-0'` — 20 файлов; окна вживую не открывал | К |
| F-07 | Фильтры | Чип: `tasks/page.tsx:111`, `incoming/page.tsx:162`, `today/page.tsx:238`, `audit/page.tsx:223`. Переключатель: `team/page.tsx:117,137`, `team/[user_id]/page.tsx:149`, `guide/page.tsx:801`, `components/pipeline/PipelineList.tsx:100`, `components/today/TeamOverview.tsx:172`, `VoiceCard.tsx:86`, `InflowCard.tsx:101`, `ManagerSpeedCard.tsx:78` | Чип фильтра: 25px/13px в «Задачах» и «Входящих», 27px/11px моно в «Журнале». Переключатель-сегмент собран 9 раз; активный пункт то с тенью, то без | Чипы — пилюли из общих компонентов; `shadow-sm` запрещён | medium | Замер; `grep` | Б+К |
| F-08 | Фильтры | `components/pipeline/PipelineHeader.tsx:165` (32px, фон кремовый), `companies/page.tsx:194` (35px, белый), `tasks/page.tsx:464` (39px, белый), `components/leads-pool/PoolFilterBar.tsx:138` (40px, кремовый); `components/ui/MultiSelectDropdown.tsx:81` (кнопка фильтра 32px/11px, в «Базе лидов» 40px/12px) | Поле поиска четырёх высот и двух фонов; кнопки-фильтры двух размеров | Инпуты — `C.form.field`: белые, с границей, пилюля | medium | Замер | Б+К |
| F-09 | Формы | `components/leads-pool/PoolFilterBar.tsx:240`, `components/settings/TeamSection.tsx` (выбор роли, 27px/11px), ещё 15 файлов — 30 штук | Системные выпадающие списки `<select>` рядом с собственными. В «Базе лидов» «Все источники» — системный список в одном ряду с восемью собственными | Стейтфул-контролы — на Radix, из `components/ui` | medium | Скриншоты `/leads-pool`, `/settings?section=team`; `grep '<select'` = 30 | Б+К |
| F-10 | Цвета | `components/import/steps/BulkUpdatePreview.tsx` (10), `ProgressStep.tsx` (5), `MappingStep.tsx` (4), `PreviewStep.tsx` (2), `UploadStep.tsx` (2), `components/import/ImportWizard.tsx:194,214`, `components/forms/FormEditor.tsx:518,733,870,936`, `components/export/AIBulkUpdateModal.tsx:161,214`, `ExportPopover.tsx:336`, `components/inbox/UnmatchedMessagesSection.tsx:32-36`, `app/(app)/error.tsx:38-47` | 40 строк со стандартными цветами Tailwind: `amber-*`, `emerald-*`, `sky-200`, `violet-200`, `neutral-*` | «Все цвета — только отсюда»; успех `success`, предупреждение `warning`, инфо `info` | medium | `grep` по стандартной палитре; мастер импорта вживую не открывал | К |
| F-11 | Тени | `components/today/TeamOverview.tsx:185`, `VoiceCard.tsx:99`, `ManagerSpeedCard.tsx:91` (`shadow-sm`); `components/ui/MultiSelectDropdown.tsx:99`, `components/pipeline/OwnerScopeDropdown.tsx:116` (своя тень вместо `shadow-overlay`); `components/search/GlobalSearch.tsx:257` | Запрещённая `shadow-sm` в трёх местах, произвольная тень в трёх | Единственная тень — `shadow-overlay`, только для оверлеев | medium | `grep 'shadow'` | К |
| F-12 | Скругления | `components/leads-pool/NeedsReviewRow.tsx:51,64,78,89,102`, `PoolRow.tsx:101`, `audit/page.tsx:83-87`, `components/lead-card/TasksTab.tsx:328`, `feed/FeedComposer.tsx:329` (`rounded-2xl`), чекбоксы: `components/ui/MultiSelectDropdown.tsx:123`, `components/forms/FormEditor.tsx:642,662`, `components/lead-card/GateModal.tsx:170`, `components/settings/CustomFieldsSection.tsx:373`, `components/automations/AutomationEditor.tsx:664` | 17 строк с чужими скруглениями: голый `rounded` (4px) и `rounded-2xl`. Плюс `rounded-3xl` в трёх окнах (см. F-06). `rounded-sm` на столбиках графиков и квадратиках легенды — это метки данных, не трогать | Роли: `full` / `md` 12 / `lg` 24 / `xl` 28 / `card` 32 | low | `grep`; в браузере видны «квадратные» кнопки 19px в `/leads-pool` | Б+К |
| F-13 | Пусто | `forms/page.tsx:267`, `incoming/page.tsx:331` (текст без карточки, заголовок 12px); `automations/page.tsx:91` (полупрозрачная карточка, текст 12 и 11px); `leads-pool/page.tsx:460` (своя белая карточка `p-10`); `tasks/page.tsx` (пунктирная рамка `Empty` внутри белой карточки — рамка в рамке) | Четыре вида пустого состояния | Пустые состояния — компонент `Empty` | medium | Скриншоты `/incoming`, `/automations`, `/tasks`, `/triage` | Б+К |
| F-14 | Загрузка | `companies/page.tsx:233`, `tasks/page.tsx:472`, `components/lead-card/LeadCard.tsx:64` и ещё 24 файла | «Загрузка…» простым текстом в 27 файлах; рядом — крутилка `Loader2` (67 файлов) и серые заглушки (15 файлов). «Компании» грузятся дольше 3 секунд с одной строчкой текста | Состояние loading обязательно; единый вид не задан — см. вопрос 6 | medium | Скриншот `/companies` на 3-й секунде; `grep` | Б+К |
| F-15 | Шрифт | `audit/page.tsx:223,240`, `components/settings/TeamSection.tsx:150`, `PipelinesSection.tsx:158`, `forms/page.tsx:98`, `settings/profile/page.tsx:98,202`, блок «Информация об аккаунте» там же | Моноширинный шрифт на заголовках таблиц, чипах, ссылке «Назад к настройкам», тексте ошибки, подписях «Роль / В системе с». Всего `font-mono` 171 строка + `T.mono` 84 — не всё ошибка, разбирать по месту | Моно — только ID, email, ИНН, таймстемпы | medium | Скриншоты `/audit`, `/forms`, `/settings/profile` | Б+К |
| F-16 | Акцент | `companies/page.tsx:33`, `components/leads-pool/PoolRow.tsx:135`, `components/team/WorkloadTable.tsx:48` | 445 названий компаний оранжевым; 50 оранжевых кнопок «Взять в работу» на странице; имена менеджеров оранжевым | Акцент единственный, ≤ 10% | medium | Скриншоты `/companies`, `/leads-pool`, `/team` | Б |
| F-17 | /leads/[id] | `components/lead-card/StagesStepper.tsx:137` | Подписи этапов наезжают друг на друга: «Не отвечаетПервый контакт», «КвалификацияВстреча_презент…». Подпись шириной 112px (`w-28`), а шаг между 12 кружками ≈ 70px | — (баг вёрстки) | high | Скриншот карточки лида, 1440 | Б+К |
| F-18 | /map, телефон | `app/(app)/map/page.tsx:9` | Рамка карты занимает 67–830px при экране 812px; нижняя панель CRM (751–812px) закрывает кнопки масштаба. В коде высота `100dvh − 49px`, а шапка на телефоне 67px и нижняя панель 61px не учтена | Мобильная версия обязательна | high | Замер скриптом на 375×812; скриншот | Б+К |
| F-19 | /companies, телефон | `companies/page.tsx:185` | Поле поиска сжато до ~65px, видно «Пои»: три кнопки-фильтра в том же ряду не переносятся | — (баг вёрстки) | medium | Скриншот 375px | Б+К |
| F-20 | /settings, телефон | `components/settings/PipelinesSection.tsx` (шапка раздела) | Кнопка «Новая воронка» ломается на две строки | — | low | Скриншот 375px; строку не искал | Б |
| F-21 | Карточки записей | `companies/[id]/page.tsx:141,227`; `components/lead-card/LeadCard.tsx:273,329` | Карточка компании и карточка лида ограничены 1152px (`max-w-6xl`), остальные страницы — 1760px. У компании карточки с отступами 12/16, 16 и 20px при радиусе 32px | Карточки `p-6`; ширина — `PageContainer` (вариант `detail` заготовлен, но не используется) | medium | Замер в браузере | Б+К |
| F-22 | Тексты | `forecast/page.tsx:340` (подписи KPI капсом), `forecast/page.tsx:103` («Заполните `deal_amount`…»), `automations/page.tsx:67` («В v1 отправка… придёт в 2.6+») | Капс на подписях KPI; служебные слова в текстах для менеджера | `globals.css`: «капслок остался только у `.type-table-header`» | low | Скриншоты `/forecast`, `/automations` | Б+К |
| F-23 | Отступы | Весь `apps/web` | Вне шкалы 4-8-12-16-24-32: 6px — 328 строк, 10px — 163, 2px — 145, 20px — 122, 14px — 21, 28/36/40px — 23. В том числе в самих компонентах: `Badge` (`py-0.5`), `Button` (`gap-1.5`, `py-2.5`), `C.form.field` (`py-2.5`), `Card` (`p-5`) | «Сетка 4-8-12-16-24-32»; `p-5` разрешён только на `/today` | medium | `grep` по `p/m/gap/space-*` с 0.5, 1.5, 2.5, 3.5, 5, 7, 9, 10 | К |
| F-24 | Эталон | `.interface-design/system.md:63-65,83,98`; `lib/design-system.ts:76-86`; `eslint.config.mjs:14` | Эталон спорит с кодом: пишет, что `rounded-md` не переопределён (переопределён, `tailwind.config.ts:79`); веса заголовков и цифр 700 (в `globals.css` 600 и 500); подпись «12/500/капс» (в коде 12/400 без капса); ширина `max-w-[1800px]` (в коде `max-w-page` 1760px). `C.layout` не используется нигде. В ESLint комментарий про «~229 произвольных значений» — их 2, оба в мёртвом `C.layout` | — | low | Сверка файлов; `grep 'C\.layout\.'` = 0 | К |
| F-25 | Диалоги | `components/lead-card/LeadInfoBlock.tsx:629`, `QuoteBuilder.tsx:275,284,296,524`, `components/import/ImportWizard.tsx:64` | Системное окно браузера `window.confirm` — 6 вызовов | Есть `InlineConfirm` и `Modal` | low | `grep 'confirm('` | К |
| F-26 | Экран ошибки | `app/(app)/error.tsx:37-47` | `text-xl font-semibold`, цвета `neutral-*`, кнопка `bg-neutral-700` | Токены и `.type-*` | low | Только код, экран не вызывал | К |
| F-27 | Бейджи | `incoming/page.tsx:326` (`rounded-md uppercase tracking-wider`), `components/leads-pool/PoolRow.tsx:101`, `NeedsReviewRow.tsx:51` | Статусы-бейджи собраны вручную, квадратные; `<Badge>` используется в 10 файлах | Бейджи — `rounded-full`, компонент `Badge` | low | Скриншот `/leads-pool` (статус «pool») | Б+К |

### 2.2. Карта (`DrinkX_Interactive_Map_Russia.html`, другой репозиторий)

| ID | Строки | Что не так | Что говорит system.md | Важность | Статус |
|---|---|---|---|---|---|
| M-01 | 10–27 | Своя палитра `--tm-*`: фон `#f6f6f2`, акцент `#ff5a1f`, чёрный `#0a0a09`, зелёный `#1f9d68`, красный `#e33a2c`, синий `#3478f6` — ни один цвет не совпадает с CRM | Палитра CRM, новых hex не вводить | high | Б+К |
| M-02 | 16–18 | Шрифты Inter, Arial, Arial Black, IBM Plex Mono. В файле они не подключены — браузер берёт системные | Manrope + JetBrains Mono; Inter и Arial запрещены | high | К |
| M-03 | 43, 48, 57, 65, 106, 124, 213 | Чёрные рамки `border-strong` на шапке, переключателе, кнопках, поиске, кнопках масштаба, окне источников | Границы `#D6D4CE` | high | Б+К |
| M-04 | 21, 48, 57, 65, 108, 124, 126, 132 | Скругление 8px у кнопок, поиска, узлов схемы, панелей; 4px у бейджей | Кнопки и инпуты — пилюли; блоки 12/24/28/32px | high | Б+К |
| M-05 | 53, 74, 138, 144, 154 | Активные состояния — чёрная заливка (вкладки, чипы, шапка таблицы, ссылки «сайт») | Активное — акцент или белая пилюля на панели | high | Б+К |
| M-06 | 97–100 | Фон схемы в клетку | Ровный кремовый канвас | medium | Б+К |
| M-07 | 47, 55, 75, 79, 105, 115, 116, 128, 160–162, 175–176, 195, 198 | Моноширинный текст на подписях, цифрах, легенде, счётчиках | Моно — только ID, ИНН, таймстемпы | medium | Б+К |
| M-08 | 250 (`.brand`), 261 (`#btnWorld`) | Внутри CRM у карты своя шапка с логотипом «DrinkX» и ссылкой «Карта рынков» — на экране два логотипа | Одна оболочка | medium | Б |
| M-09 | 24, 110, 126 | Тени на наведении у узлов и у легенды | Карточки без теней | low | К |
| M-10 | 324, 344 (данные), 284–286, 3758 | Цвета сегментов и линий связей заданы hex прямо в данных и скрипте | Категории — палитра `chart-1..6` | medium | К |

---

## 3. План работ

Порядок: сначала волна A (общие компоненты), потом волна B (разделы — можно параллельно), карта отдельно. Внутри волны пакеты не делят файлы; исключения названы явно.

Общие правила для всех пакетов:

- Только внешний вид. Логику, запросы, тексты (кроме F-22) и поведение не трогать.
- Не переименовывать и не удалять пропсы и экспорты.
- Не трогать: цвета этапов в `guide/page.tsx`, `components/ui/Chart.tsx`, `rounded-sm` на столбиках графиков и квадратиках легенды, `conic-gradient` на странице входа, `app/global-error.tsx`, `lib/ui/appearance.ts`.
- Новых цветов, теней, шрифтов, зависимостей не вводить.
- Каждый пакет заканчивается: `pnpm --dir apps/web typecheck && pnpm --dir apps/web lint && pnpm --dir apps/web test`.

### Волна A — общие компоненты

**A-1. Эталон и линтер**

- Цель: эталон совпадает с кодом (F-24).
- Файлы: `.interface-design/system.md`, `apps/web/eslint.config.mjs`.
- Что сделать: в `system.md` исправить веса (`page-title` 28/600, `kpi-number` 24/500, `kpi-number-lg` 32/500, `caption` 12/400 без капса); убрать абзац «`rounded-md` НЕ переопределён»; ширину страницы записать как `max-w-page` (1760px) через `PageContainer`; дописать размеры кнопок, чипа, сегмента и поиска из A-2 и A-4; дописать решение по отступам (вопрос 5). В ESLint поправить комментарий про «~229».
- Ограничения: `globals.css` и `tailwind.config.ts` не менять.
- Проверка: глазами сверить числа с `globals.css:74-190` и `tailwind.config.ts`.
- Параллельно: да.

**A-2. Кнопка**

- Цель: одна кнопка с тремя размерами (F-01, F-02).
- Файлы: `apps/web/components/ui/Button.tsx`, `apps/web/lib/design-system.ts`.
- Что сделать:
  - В `C.button.*` и зеркальных вариантах `Button.tsx` заменить `font-medium` на `font-semibold`.
  - Размеры: `sm` → `h-8 px-3 type-button` (32px, панели фильтров и строки таблиц); `default` → `h-10 px-4 type-button` (40px, главная кнопка страницы, низ окон); `lg` → `h-12 px-6 type-button`; `icon` → `h-10 w-10 p-0`; добавить `icon-sm` → `h-8 w-8 p-0`.
  - `gap-1.5` в общей части → `gap-2`.
  - Удалить неиспользуемый `C.layout` (строки 76–86).
- Ограничения: имена вариантов (`primary`, `ghost`, `pill`, `nav`, `destructive`, `link`) и `asChild` сохранить. Строки `C.button.*` и варианты в `Button.tsx` должны остаться посимвольно одинаковыми.
- Проверка: тесты; на `/pipeline` кнопка «+ Лид» — 40px, 13px, вес 600 (замер в инструментах разработчика).
- Параллельно: да.

**A-3. Модальное окно**

- Цель: `Modal` по эталону (F-06).
- Файлы: `apps/web/components/ui/Modal.tsx`.
- Что сделать: строка 86 — `rounded-3xl` → `rounded-xl`. Затемнение `bg-black/40` оставить — это и будет общий стандарт.
- Ограничения: фокус-ловушку, Escape, анимации не трогать.
- Проверка: открыть «Новая задача» на `/tasks` — радиус окна 28px.
- Параллельно: да.

**A-4. Новые общие компоненты**

- Цель: дать разделам готовые чип, сегмент, поиск и загрузку (F-07, F-08, F-11, F-14).
- Файлы: новые `apps/web/components/ui/FilterChip.tsx`, `SegmentedControl.tsx`, `SearchInput.tsx`, `LoadingState.tsx`; правка `apps/web/components/ui/MultiSelectDropdown.tsx`.
- Что сделать:
  - `FilterChip` — кнопка с `aria-pressed`: `inline-flex items-center gap-2 h-8 px-3 rounded-full type-button transition-colors` + `C.focusRing`; активный `bg-brand-accent text-white`, обычный `bg-brand-panel text-brand-muted-strong hover:bg-brand-border`. Пропсы: `active`, `onClick`, `children`, `className`.
  - `SegmentedControl` — `options: {value, label}[]`, `value`, `onChange`, `ariaLabel`. Обёртка `inline-flex bg-brand-panel rounded-full p-1 gap-1`, `role="group"`; пункт `h-8 px-3 rounded-full type-button transition-colors`, активный `bg-white text-brand-primary` (без тени), обычный `text-brand-muted hover:text-brand-primary`, `aria-pressed`.
  - `SearchInput` — обёртка `relative`, иконка `Search` 14px слева, поле `h-10 w-full pl-8 pr-3 rounded-full bg-white border border-brand-border type-body text-brand-primary outline-none focus:border-brand-accent` + кольцо фокуса как в `C.form.field`. Пропс `size`: `sm` (`h-8`) и `default`. Остальные пропсы — как у `<input>`.
  - `LoadingState` — по центру `Loader2` 20px `animate-spin text-brand-muted` и необязательная подпись `type-caption text-brand-muted`; отступ `py-12`.
  - `MultiSelectDropdown.tsx:99` — тень → `shadow-overlay`; `:81` — `duration-300` → `duration-200`, `text-xs font-semibold` → `type-button`; `:123` — `rounded` → `rounded-md`.
- Ограничения: в `MultiSelectDropdown` классы `left-0` / `right-0` меню не менять — их проверяет тест. Компоненты без состояния, без новых зависимостей.
- Проверка: `pnpm --dir apps/web test` (в т.ч. `MultiSelectDropdown.test.tsx`).
- Параллельно: да.

**A-5. Оболочка и разное**

- Цель: мелочи вне разделов (F-18, F-26, F-06, F-11).
- Файлы: `apps/web/app/(app)/map/page.tsx`, `apps/web/app/(app)/error.tsx`, `apps/web/components/search/GlobalSearch.tsx`.
- Что сделать:
  - `map/page.tsx`: на телефоне высота рамки = экран − шапка − нижняя панель. Сначала выяснить, почему `<main>` получает `pb-24` (`AppShell.tsx:194`), и выбрать: либо рамка `h-[calc(100dvh-8rem)]`, либо отрицательный нижний отступ. Поправить комментарий про 49px.
  - `error.tsx`: `text-xl font-semibold` → `type-section-title`; `text-neutral-600/400` → `text-brand-muted`; кнопка → `<Button>`.
  - `GlobalSearch.tsx:91` — `rounded-3xl` → `rounded-xl`; `:257` — убрать произвольную тень у `kbd`.
- Ограничения: `AppShell.tsx` не трогать (в другой рабочей копии по нему есть незакоммиченные правки — см. вопрос 8).
- Проверка: `/map` на 375×812 — кнопки «+», «−», «⤢» целиком видны над нижней панелью, страница не прокручивается; ⌘K — радиус окна 28px.
- Параллельно: да.

### Волна B — разделы

Все пакеты B зависят от волны A и независимы друг от друга. Общий рецепт для каждого:

1. Главная кнопка страницы и кнопки в окнах → `<Button>` (страница — `default`, панель фильтров и строки — `sm`).
2. Заголовки таблиц → `className="… type-table-header text-brand-muted"`; убрать `T.mono`, `uppercase`, `tracking-*`, `font-semibold`, `font-medium` с `th` и со строки заголовка. Числовые колонки — `text-right tabular-nums`.
3. Чипы → `FilterChip`, сегменты → `SegmentedControl`, поиск → `SearchInput`.
4. Самодельное окно → `Modal` (содержимое перенести как есть, обёртку удалить).
5. Пустое состояние → `Empty` + `EmptyHeader` / `EmptyMedia` / `EmptyTitle` / `EmptyDescription`; если `Empty` стоит внутри белой карточки — передать `className="border-0 p-0"`, чтобы не было рамки в рамке.
6. «Загрузка…» на уровне страницы или блока → `LoadingState`.
7. `active:scale-[0.98]` → `[0.96]`; `duration-300` → `duration-200`; интерактивным элементам без кольца фокуса добавить `C.focusRing`.
8. Стандартные цвета Tailwind → токены: `emerald-*` → `success`, `amber-*` → `warning`, `sky-*` → `info`, `neutral-*` → `brand-muted` / `brand-panel`. Светлые подложки: `bg-success/10`, `bg-warning/10`; границы: `border-success/20`, `border-warning/20`.

| Пакет | Раздел | Файлы | Что именно сверх рецепта | Проверка в браузере |
|---|---|---|---|---|
| B-1 | /today | `app/(app)/today/page.tsx`, `components/today/TeamOverview.tsx`, `VoiceCard.tsx`, `ManagerSpeedCard.tsx`, `InflowCard.tsx`, `RemindersWidget.tsx` | Четыре сегмента → `SegmentedControl` (уйдёт `shadow-sm`); локальный `FilterChip` (`page.tsx:238`) → общий; `InflowCard.tsx:281` — заголовок таблицы; `InflowCard.tsx:278` `min-w-[28rem]` → `min-w-md`. Плотность `p-5` и `gap-3` оставить — она разрешена эталоном. **Конфликт: см. вопрос 8** | `/today` под руководителем: сегменты без тени, 32px |
| B-2 | /tasks | `app/(app)/tasks/page.tsx`, `components/tasks/TaskCreateModal.tsx`, `TaskEditModal.tsx`, `TaskTable.tsx` | Локальный `Chip` (`:111`) → `FilterChip`; поиск (`:464`) → `SearchInput`; `:472` → `LoadingState`; пустое состояние без рамки в рамке | «Новая задача» 40px; чипы 32px; три теста страницы зелёные |
| B-3 | /pipeline | `components/pipeline/PipelineHeader.tsx`, `PipelineList.tsx`, `OwnerScopeDropdown.tsx`, `CreateLeadModal.tsx`, `SprintModal.tsx` | Поиск (`:165`) → `SearchInput size="sm"`; кнопки «Импорт», «Экспорт» → `<Button variant="ghost" size="sm">`, «+ Лид» → `size="sm"` (полоса плотная, все контролы 32px); отступы полосы — как у `PageContainer` (`px-4 sm:px-6 lg:px-8 2xl:px-12`); `OwnerScopeDropdown.tsx:116` → `shadow-overlay`; оба окна → `Modal`, убрать `backdrop-blur-sm`; `PipelineList.tsx:100` → `SegmentedControl` | Все контролы шапки одной высоты; окно «Лид» 28px, без размытия |
| B-4 | /incoming, /triage | `app/(app)/incoming/page.tsx`, `app/(app)/triage/page.tsx`, `components/inbox/UnmatchedMessagesSection.tsx` | `Chip` (`incoming:162`) → `FilterChip`; `EmptyState` (`:331`) → `Empty`; бейдж статуса (`:326`) → `<Badge>`; `triage/page.tsx:8` — добавить `icon={<MessageCircle size={20} />}`; в `UnmatchedMessagesSection.tsx:32-36` `sky-200` → `border-info/20`, `amber-200` → `border-warning/20`, `violet-200` → `border-brand-border` (фиолетового токена нет) | `/incoming`: пустое состояние такое же, как на `/triage` |
| B-5 | /leads-pool | `app/(app)/leads-pool/page.tsx`, `components/leads-pool/PoolFilterBar.tsx`, `PoolRow.tsx`, `NeedsReviewRow.tsx`, `AssignLeadsModal.tsx` | `PoolRow.tsx:135` «Взять в работу» → `<Button variant="pill" size="sm">` (вопрос 3); `NeedsReviewRow` — кнопки → `<Button size="sm">`, метка → `<Badge variant="warning">`; `PoolRow.tsx:101` → `<Badge variant="accent">`; `page.tsx:460` → `Empty`; `:448` → `LoadingState`; поиск → `SearchInput`; отступы белой полосы — как у `PageContainer`. `<select>` «Все источники» (`PoolFilterBar.tsx:240`) оставить системным, выровнять высоту и шрифт с соседями | Оранжевого в таблице нет, кроме метки сегмента; два теста страницы зелёные |
| B-6 | /companies | `app/(app)/companies/page.tsx`, `app/(app)/companies/[id]/page.tsx`, `components/companies/CompanyMergeModal.tsx` | `page.tsx:33` название → `text-brand-primary font-medium`, оранжевый только на наведении (`group-hover:text-brand-accent-text`); `DataTable` обернуть в `<Card padding="none">` с `overflow-hidden`; `:185` — на телефоне поиск отдельной строкой (`w-full sm:w-auto sm:flex-1`); `:233` → `LoadingState`; `[id]/page.tsx:163` `h1` → `type-page-title`; карточки компании → `p-6`, плитки KPI → `p-4`; `CompanyMergeModal` → `Modal` | 375px: поиск на всю ширину; таблица в белой карточке |
| B-7 | /forecast | `app/(app)/forecast/page.tsx` | `PageHeader` — добавить `icon={<TrendingUp size={20} />}`; `:155,229` — заголовки таблиц; `:340` — убрать `uppercase tracking-wider font-semibold`, оставить `type-caption`; `:103` — текст «Укажите сумму сделки в активных лидах — и здесь появится воронка по сумме» | Два теста страницы зелёные; подписи KPI строчными |
| B-8 | /team | `app/(app)/team/page.tsx`, `app/(app)/team/[user_id]/page.tsx`, `components/team/WorkloadTable.tsx` | Три сегмента → `SegmentedControl`; `WorkloadTable.tsx:31,33` — заголовки (образец чисел в этом файле не трогать); `:48` имя → `text-brand-primary hover:text-brand-accent-text`; `[user_id]/page.tsx:115` `h1` → `type-page-title` | `/team`: заголовки таблицы капсом 11px, как в «Базе лидов» |
| B-9 | /automations | `app/(app)/automations/page.tsx`, `components/automations/AutomationsTable.tsx`, `AutomationEditor.tsx`, `RunsDrawer.tsx`, `RunRow.tsx`, `DeleteAutomationModal.tsx` | `page.tsx:91` → `Empty`; `:67` — убрать из подзаголовка «В v1… 2.6+», оставить первое предложение; `AutomationEditor` → `Modal`, чекбокс `:664` `rounded` → `rounded-md`; `RunsDrawer` — боковая панель, оставить самодельной, проверить `shadow-overlay` | Кнопка «Новая автоматизация» 40px |
| B-10 | /forms | `app/(app)/forms/page.tsx`, `components/forms/FormEditor.tsx`, `FormStatsCard.tsx` | `EmptyState` (`:267`) → `Empty`; окно (`:385`) → `Modal`; `FormEditor` → `Modal`; `FormEditor.tsx:518,733,936` `amber-*` → `warning`, `:870` `bg-emerald-600` → `bg-success`; чекбоксы `:642,662` → `rounded-md`; счётчик `:98` — убрать `font-mono`, оставить `tabular-nums`. Колонку `slug` оставить моно (это идентификатор) | Заголовки обеих таблиц одинаковые, не моно |
| B-11 | /audit | `app/(app)/audit/page.tsx` | Чипы (`:223`) → `FilterChip`; заголовки (`:240` и далее); заглушки `:83-87` `rounded` → `rounded-full`. Моно в ячейках (время, код действия, ID, JSON) оставить | Чипы как на `/tasks` |
| B-12 | /settings | `app/(app)/settings/page.tsx`, `app/(app)/settings/profile/page.tsx`, все `components/settings/*` | `profile/page.tsx:103` `h1` → `type-page-title`; `:98` и `:202` — убрать `font-mono`; `:209` → `<Button>`; подписи блока «Информация об аккаунте» → `type-caption`; заголовки таблиц в `TeamSection`, `PipelinesSection`, `TemplatesSection`; шесть окон (`TeamSection:446,567`, `PipelinesSection:326`, `PipelineEditor:233`, `CustomFieldsSection:249`, `TemplatesSection:275`) → `Modal`; шапка `PipelinesSection` на телефоне: кнопке `whitespace-nowrap shrink-0`, блок с текстом переносится; `CustomFieldsSection.tsx:373` → `rounded-md`. Пакет большой — можно делить по файлам на двух исполнителей | 375px: «Новая воронка» в одну строку; окно «Пригласить» 28px |
| B-13 | Карточка лида | `components/lead-card/*` (кроме вопроса 8) | **F-17**: в `StagesStepper.tsx:137` подписи показывать только у текущего, первого и последнего этапа, остальные — по наведению через готовый `title` или `Tooltip`; ширина подписи не шире шага. `window.confirm` (`LeadInfoBlock:629`, `QuoteBuilder:275,284,296,524`) → `Modal` с двумя кнопками; `FeedComposer.tsx:329` `rounded-2xl` → `rounded-xl`; `TasksTab.tsx:328` `rounded` → `rounded-full`; `GateModal.tsx:170` → `rounded-md`; `LeadCard.tsx:64` → `LoadingState`. `QuoteDocument` и `shadow-paper` не трогать. **Конфликт: см. вопрос 8** | Лид с 12 этапами на 1440 и 1024: подписи не пересекаются |
| B-14 | Импорт и экспорт | `components/import/**`, `components/export/**` | Все `amber-*` / `emerald-*` → `warning` / `success` (рецепт, п. 8); `ImportWizard` и `AIBulkUpdateModal` → `Modal`; `ImportWizard.tsx:64` `window.confirm` → `Modal`. `ExportPopover` — поповер, проверить `rounded-xl` + `shadow-overlay` | Пройти мастер импорта до шага предпросмотра на тестовом файле, **без подтверждения загрузки** |
| B-15 | /guide, /knowledge | `app/(app)/guide/page.tsx`, `app/(app)/knowledge/page.tsx` | `guide/page.tsx:801` → `SegmentedControl`. Цвета этапов и тёмный баннер не трогать | `page.test.tsx` зелёный |

### Отдельно — карта

**M. Привести карту к стилю CRM**

- Цель: карта внутри CRM выглядит частью CRM (M-01…M-10).
- Репозиторий и файлы: `~/Projects/DrinkX-Market-Research/DrinkX_Interactive_Map_Russia.html`, `build_site.py`; новые `fonts/Manrope-Variable.woff2`, `fonts/JetBrainsMono-Variable.woff2` (скопировать из `apps/web/app/fonts/` вместе с файлами лицензии OFL).
- Что сделать:
  1. **Токены (строки 10–27)**: `canvas` `#F5F4F0`; `surface-muted` `#E5E3DC`; `inverse` и `text` `#111111`; `text-secondary` и `text-muted` `#6B6B6B`; `border` и `border-strong` `#D6D4CE`; `accent` `#FF4E00`; `accent-hover` `#D63F00`; `success` `#2D7A5A`; `danger` `#B23A48`; `info` `#2B5BA8`. Радиусы: `xs` 12px, `sm` 12px, `md` 24px, `lg` 28px, `pill` 999px. Тени: `raised` → `none`, `floating` → `0 16px 48px -16px rgba(17,17,17,0.18)`. Кольцо фокуса → `0 0 0 2px #F5F4F0, 0 0 0 4px #FF4E00`. Удалить `--tm-space-5` (20px) и `--tm-grid-size`; 20px заменить на 16 или 24 по месту.
  2. **Шрифты**: добавить `@font-face` для Manrope и JetBrains Mono с путём `fonts/…woff2`; `--tm-font-sans` и `--tm-font-display` → `Manrope, system-ui, sans-serif`; `--tm-font-mono` → `"JetBrains Mono", ui-monospace, monospace`. В `build_site.py` копировать папку `fonts/` в `site/fonts/`.
  3. **Кнопки, поиск, вкладки**: `.btn-ghost`, `.search`, `.viewswitch`, `.mapctl button`, `.closebtn`, `.node-site`, `.sites a` — радиус `pill`, граница `#D6D4CE`. Вес 700 → 600, `letter-spacing` убрать. `.search` высота 40px, шрифт 14px. `.viewswitch` — как сегмент CRM: фон `#E5E3DC`, внутренний отступ 4px, без границ между пунктами, активный — белая пилюля с чёрным текстом. `.chip[aria-pressed="true"]` — фон `#FF4E00`, белый текст; обычный чип — фон `#E5E3DC` без границы. `.sites a` — фон `#FF4E00`.
  4. **Поверхности**: `.node` радиус 12px; `.legend`, `.callout`, `.fixcard`, `table.grid` — 24px (таблице `overflow: hidden`); `dialog` — 28px; `.hull` — 28px, пунктир цветом `#D6D4CE`. У `.callout`, `.role`, `.node.warn` убрать цветную левую полосу 3px — заменить фоном `#FFE1D6`. У `.node:hover` убрать подъём и тень — менять только цвет границы.
  5. **Фон схемы (97–100)**: убрать два `linear-gradient`, оставить `background-color`.
  6. **Таблица (144)**: шапка — фон `#F5F4F0`, текст `#6B6B6B`, 11px, вес 600, капс, разрядка 0.06em.
  7. **Моно**: оставить `var(--tm-font-mono)` только для ИНН и номеров источников (`.item .src`, значения ИНН). Остальным — `var(--tm-font-sans)`, числам `font-variant-numeric: tabular-nums`.
  8. **Заголовки**: `.pane h2` 28px/600, `.insp-inner h2` 20px/600, `.pane h3` 16px/600; `body` 14px.
  9. **Цвета в данных и скрипте**: сегменты (строки 324–344) — `#FF4E00`, `#2B5BA8`, `#2D7A5A`, `#B7672D`, `#6B6B6B`; линии связей (284–286 и 3758) — `#FF4E00`, `#111111`, `#6B6B6B`; `#a82a20` → `#B23A48`; цвета `.bdg.*` (132–138) — те же `success`, `rose`, `info`, `warning` с подложкой 10%.
  10. **Двойная шапка**: в скрипте при `window.self !== window.top` вешать на `<html>` класс `embedded`; в стилях `.embedded .brand, .embedded #btnWorld { display: none }`.
- Ограничения: JSON-блок `id="data"` кроме пяти значений `"c"` не трогать; идентификаторы элементов и `data-*` не менять; новых внешних запросов (Google Fonts и подобных) не добавлять; `site/` руками не править.
- Проверка: `python3 build_site.py`, открыть `site/karta-rf.html` локально на 1440 и 375 — пять вкладок, карточка компании, окно «Источники». После выкладки — `/map` в CRM.
- Выкладка: `rsync` на боевой сервер по `DEPLOY.md` — это изменение вне репозитория, делать только после согласия владельца.
- Параллельно: да, с любым пакетом CRM.

### Последний шаг — защита от отката

**Z. Правило линтера**

- Файлы: `apps/web/eslint.config.mjs` (после A-1, последовательно).
- Что сделать: в локальное правило добавить предупреждения на `shadow-sm|md|lg|xl|2xl`, на стандартные цвета Tailwind (`(bg|text|border)-(red|amber|emerald|sky|violet|neutral|gray|slate|…)-\d+`) и на `active:scale-[0.98]`.
- Проверка: `pnpm --dir apps/web lint` — ноль предупреждений этих видов.

Итого пакетов: **22** (A — 5, B — 15, карта — 1, линтер — 1).

Про параллельность: все 15 пакетов B независимы, но запускать 15 исполнителей разом дорого. Разумнее 3–4 цепочки: (B-1, B-2, B-3, B-4), (B-5, B-6, B-7, B-8), (B-9, B-10, B-11, B-15), (B-12, B-13, B-14).

---

## 4. План проверки

Команды (из корня репозитория):

```
pnpm --dir apps/web typecheck
pnpm --dir apps/web lint
pnpm --dir apps/web test
pnpm --dir apps/web build
```

`build` обязателен: правки затрагивают страницы App Router. Тесты, которые смотрят на классы и могут упасть: `components/ui/MultiSelectDropdown.test.tsx` (`left-0` / `right-0`), `components/ui/Badge.test.tsx`, `components/today/ManagerSpeedCard.test.tsx` (`text-rose`).

В описании PR отметить «Гайд не меняется» — иначе сработает проверка Guide check (правки чисто визуальные).

Скриншоты после правок — каждый маршрут на 1440×900 и 375×812:

| Маршрут | На что смотреть |
|---|---|
| `/today` | Сегменты без тени; кнопки 40px |
| `/tasks` | Кнопка 40px, чипы 32px, поиск 40px, пустое состояние без двойной рамки |
| `/forecast` | Иконка в шапке, подписи KPI строчными, заголовки таблиц |
| `/pipeline` | Все контролы шапки 32px; окно «Лид» |
| `/incoming`, `/triage` | Одинаковые пустые состояния; иконка у «Мессенджеров» |
| `/leads-pool` | Нет 50 оранжевых кнопок; бейджи-пилюли |
| `/companies`, `/companies/[id]` | Таблица в карточке, названия чёрным; 375 — поиск на всю ширину; `h1` 28px |
| `/team`, `/team/[user_id]` | Заголовки таблицы; сегменты |
| `/automations`, `/forms`, `/audit` | Кнопки 40px; заголовки таблиц не моно; чипы |
| `/settings`, `/settings?section=team`, `/settings/profile` | `h1` 28px; окно «Пригласить»; 375 — кнопка в одну строку |
| `/leads/[id]` | Лид с 12 этапами — подписи не наезжают; окна подтверждения |
| `/guide`, `/knowledge` | Сегмент «Руководитель / Менеджер»; цвета этапов прежние |
| `/map` | Стиль CRM, один логотип; 375 — кнопки масштаба видны |
| ⌘K, экран ошибки | Радиус окна 28px; экран ошибки в токенах |

Замер скриптом в консоли на каждой странице: у главной кнопки `getBoundingClientRect().height === 40`; у `th` — `font-size: 11px`, `text-transform: uppercase`, `letter-spacing: 0.66px`; `document.documentElement.scrollWidth === innerWidth` на 375px.

---

## 5. Что не удалось подтвердить и где искал

- **Окна и выпадающие меню вживую не открывал** — чтобы ничего не создать и не изменить на проде. F-06, F-09, F-25 и цвета мастера импорта и редактора форм (F-10) — по коду.
- **`/team/[user_id]`, `/guide/changelog`, экран ошибки** в браузере не открывал — только код.
- **Часть десктопных снимков сделана на 1024px**, а не 1440: браузер сам сбросил ширину на `/forecast`, `/pipeline`, `/incoming`. На выводы не влияет (замеры высот и шрифтов от ширины не зависят), но наложение подписей на этих ширинах отдельно не проверял.
- **Состояния под ролью менеджера** не видел — заходил администратором. `/today` менеджера, скрытые для менеджера кнопки — не проверены.
- **Заполненные состояния**: «Задачи», «Воронка» (фильтр «Мои»), «Входящие», «Автоматизации», «Мессенджеры» были пустыми — строки задач, карточки канбана, строки автоматизаций вживую не видел. `AutomationsTable`, `TaskTable`, `PipelineColumn` — по коду.
- **Контраст и фокус с клавиатуры** не проверял: наличие кольца фокуса — только по `grep` (`focus-visible:ring-2` 98 строк, `C.focusRing` 37). Сколько из 383 кнопок остались без кольца — не посчитано.
- **F-15 (моно) и F-23 (отступы)** — счётчики точные, но сколько из этих строк настоящие ошибки, не разбирал: среди 255 строк с моно много законных (ID, email, даты).
- **Шрифты карты через `/karta/fonts/`**: предполагаю, что nginx отдаст их вошедшему в CRM пользователю так же, как саму карту. Конфиг nginx на сервере не смотрел. Запасной путь — вшить шрифты в HTML как base64.
- **Соседние страницы сайта `/karta/`** (`karta.html`, главная, отчёты) не смотрел — они в том же стиле, что карта сейчас.
- **`/kp`** (статический `kp.html`, открывается в новой вкладке) и страница печати КП `/quote/[id]/print` в аудит не входили.
- **Незакоммиченные правки в другой рабочей копии** (`~/Desktop/drinkx-crm`, ветка `design/lead-header-logo`): знаю о них только из статуса git на старте сессии; сами правки не читал — доступ к той папке закрыт.

---

## 6. Вопросы, которые должен решить владелец

1. **Высота главной кнопки страницы — 40px?** Сейчас от 27 до 40. Предлагаю 40px для главных и 32px для плотных панелей («Воронка», фильтры, строки таблиц). Вариант — 36px, но его нет в шкале отступов.
2. **«Воронка» и «База лидов»: оставить белую полосу-шапку или перевести на общую шапку на кремовом фоне?** Предлагаю оставить полосу (там много фильтров, и она прилипает при прокрутке), но выровнять отступы и размеры. В плане заложен этот вариант.
3. **«Взять в работу» в «Базе лидов» — серой кнопкой вместо оранжевой?** 50 оранжевых кнопок на экране спорят с правилом «акцента не больше 10%». Предлагаю серую пилюлю; оранжевой она станет только в карточке лида.
4. **Названия компаний и имена менеджеров — чёрным вместо оранжевого?** Та же причина. Оранжевый остаётся на наведении.
5. **Отступы 2, 6, 10 и 20px.** Правило «только 4-8-12-16-24-32» нарушено примерно в 800 строках, включая сами базовые компоненты. Варианты: (а) узаконить 2, 6 и 10px как «половинные шаги» внутри мелких контролов, а 20px оставить только для `/today` — тогда чистить почти нечего; (б) вычищать всё — это отдельная большая механическая работа с риском поехавшей вёрстки. Предлагаю (а). В плане массовой чистки нет.
6. **Загрузка: крутилка или серые заглушки?** Предлагаю крутилку с подписью (`LoadingState`) для страниц и блоков, а заглушки оставить там, где они уже есть (`/today`, `/audit`).
7. **Карточка лида и карточка компании — узкие (1152px) или во всю ширину, как остальные страницы?** Предлагаю оставить узкими и записать это в эталон как отдельный тип страницы. В плане ширина не меняется.
8. **Незакоммиченные правки в `~/Desktop/drinkx-crm` (ветка `design/lead-header-logo`)** задевают `AppShell.tsx`, `LeadCard.tsx`, `LeadCardHeader.tsx`, `StagesStepper.tsx`, `FeedItemSystem.tsx`, `TeamOverview.tsx`, `today/page.tsx`. Пакеты B-1 и B-13 правят те же файлы. Что сначала: довести и слить ту ветку или начинать этот проход и потом переносить?
9. **Карта: перекрашивать только карту России или весь сайт `/karta/`?** Если только её, то «Карта рынков», главная и отчёты останутся в старом чёрно-клетчатом стиле, а переход между ними будет резким. Внутри CRM видна только карта России.
10. **Выкладка карты на боевой сервер** (`rsync` по `DEPLOY.md`) — нужно отдельное «да»: это изменение вне репозитория CRM.

---

## 7. Решения по умолчанию для исполнения (05.12.2026)

Владелец этих вопросов не решал: исполнение идёт по рекомендациям аудита, владелец может поменять любое решение после просмотра.

1. Главная кнопка страницы — 40px (`Button` default), плотные панели и строки — 32px (`sm`).
2. «Воронка» и «База лидов» сохраняют белую липкую полосу, отступы выравниваются по `PageContainer`.
3. «Взять в работу» — серая пилюля (`variant="pill" size="sm"`).
4. Названия компаний и имена менеджеров — чёрным, оранжевый только при наведении.
5. Отступы — вариант (а): 2/6/10px допустимы как половинные шаги внутри мелких контролов, 20px — только `/today`. Массовой чистки нет.
6. Загрузка — `LoadingState` для страниц и блоков; существующие заглушки остаются.
7. Карточки лида и компании остаются узкими (1152px); в эталоне — тип страницы `detail`.
8. Правки в `~/Desktop/drinkx-crm` (ветка `design/lead-header-logo`) сделаны от состояния на 19.10, в `main` уже свой вариант этих экранов. Пакеты B-1 и B-13 их не учитывают.
9. Перекрашивается только карта России.
10. Выкладка карты на сервер — только после отдельного «да» владельца.
