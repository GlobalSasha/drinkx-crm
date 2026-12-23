"""Пары лидов-дублей для воронки: кто из лидов похож на кого.

`dedup.find_duplicates` ищет дубли одного открытого лида и только по домену
почты, телефону и компании. На живых данных этого мало: у каждого лида своя
запись компании, сайт не сравнивался вовсе, а «Самбери, Хабаровск» и
«Самбери Хабаровск» для него разные клиенты. Здесь — поиск по всей видимой
человеку выборке сразу, чтобы воронка могла подсветить дубли сама.

Признаки:
  • сильные — одинаковые ИНН, домен сайта, телефон, домен рабочей почты;
  • подсказка — похожее название: почти одинаковое (триграммы, как у
    pg_trgm) или короткое целиком входит в длинное.

Значение, которое делят больше `CROWD` лидов, — не признак, а шум: так
выглядят сайты-справочники (foodmarkets.ru стоит у 78 лидов) и общий
телефон головного офиса. Название из одного имени человека («Александр»)
тоже не признак: так называют заявки с сайта.

Кто что видит:
  • руководитель и админ — все пары пространства;
  • менеджер — пары, где хотя бы один лид его, а второй его или ничей
    (общая база). Лиды коллег менеджеру не показываются (решение владельца
    21.12.2026: копию из общей базы показываем и даём влить в свой лид).

Пары, отмеченные «Это разные клиенты», не возвращаются.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import combinations

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.leads.models import Lead, LeadDuplicateDismissal

# Значение ключа, общее для стольких лидов и больше, — справочник, а не клиент.
CROWD = 6
# Порог похожести названий (доля общих триграмм).
NAME_SIMILARITY = 0.6

# Сайты, которые бывают у многих несвязанных лидов: справочники, соцсети,
# карты. Сверх этого списка спасает CROWD.
_SHARED_SITES = frozenset({
    "foodmarkets.ru", "vk.com", "vk.ru", "t.me", "instagram.com", "facebook.com",
    "ok.ru", "2gis.ru", "yandex.ru", "maps.yandex.ru", "google.com", "wa.me",
    "hh.ru", "avito.ru", "zoon.ru", "rusprofile.ru", "list-org.com",
    "linkedin.com", "youtube.com", "telegram.me",
})

# Форма собственности и слова, которые не отличают клиента.
_NOISE_WORDS = frozenset({
    "ооо", "оао", "зао", "пао", "ао", "нао", "ип", "llc", "ltd", "inc",
    "сеть", "сети",
})

# Заявки с сайта и звонки часто названы именем человека. Совпадение одного
# имени ничего не говорит о клиенте.
_FIRST_NAMES = frozenset("""
александр александра алексей анастасия анатолий андрей анна антон артем артур
борис вадим валентина валерий василий вера виктор виктория виталий владимир
владислав влада галина георгий глеб григорий дарья денис дмитрий евгений евгения
екатерина елена иван игорь илья ирина кирилл константин кристина ксения лариса
леонид любовь людмила максим марат марина мария михаил надежда наталья никита
николай оксана олег ольга павел петр полина роман руслан светлана семен сергей
станислав степан тамара тарас татьяна тимур федор эдуард юлия юрий яна ярослав
ренат ринат айдар азат дина динара камила алина алена диана вероника ильяс
""".split())

_STRIP_CHARS = re.compile(r"[«»\"'’`.,!?/\\&+\-–—:;|#№*_]")
_PARENS = re.compile(r"\(.*?\)")
_SITE_PREFIX = re.compile(r"^(?:[a-z]+://)?(?:www\.)?")


def normalize_name(name: str | None, *, keep_brackets: bool = False) -> str:
    """Название без формы собственности, знаков и «ё». По умолчанию без
    текста в скобках: «Пятёрочка (Pyaterochka)» = «Пятёрочка». С
    `keep_brackets` скобки раскрываются: «Самбери (Хабаровск)» =
    «Самбери Хабаровск»."""
    s = (name or "").lower().replace("ё", "е")
    s = s.replace("(", " ").replace(")", " ") if keep_brackets else _PARENS.sub(" ", s)
    s = _STRIP_CHARS.sub(" ", s)
    return " ".join(w for w in s.split() if w not in _NOISE_WORDS)


def _trigrams(normalized: str) -> frozenset[str]:
    grams: set[str] = set()
    for word in normalized.split():
        padded = f"  {word} "
        grams.update(padded[i:i + 3] for i in range(len(padded) - 2))
    return frozenset(grams)


def name_similarity(a: str, b: str) -> float:
    """Доля общих триграмм двух нормализованных названий (как pg_trgm)."""
    ga, gb = _trigrams(a), _trigrams(b)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


def site_domain(website: str | None) -> str | None:
    s = (website or "").strip().lower()
    if not s:
        return None
    s = _SITE_PREFIX.sub("", s)
    s = re.split(r"[/?#:\s]", s, maxsplit=1)[0].strip(".")
    if "." not in s or s in _SHARED_SITES:
        return None
    return s


def inn_digits(inn: str | None) -> str | None:
    digits = re.sub(r"\D", "", inn or "")
    return digits if len(digits) in (10, 12) else None


def _is_person_name(normalized: str) -> bool:
    words = normalized.split()
    return len(words) == 1 and words[0] in _FIRST_NAMES


def _has_person_name(normalized: str) -> bool:
    return any(w in _FIRST_NAMES for w in normalized.split())


# Слова, которые есть у многих клиентов и сами клиента не называют.
_GENERIC_WORDS = frozenset("""
кофе кофейня кофейни кофеен coffee cafe кафе азс сеть ресторан ресторанов
рестобар group групп россия маркет market дистр мск москва спб питер сайт
сайта беларусь drinkx дринкх вендинг vending рус
""".split())


def _stem(word: str) -> str:
    """Слово без окончания: «булочная» и «булочные» — одно и то же."""
    return word if len(word) <= 6 else word[:-2]


def _stems(normalized: str) -> set[str]:
    return {_stem(w) for w in normalized.split() if len(w) >= 3}


_GENERIC_STEMS = frozenset(_stem(w) for w in _GENERIC_WORDS)


def names_match(a: str, b: str) -> bool:
    """Похожи ли два нормализованных названия.

    Либо они почти одинаковы (доля общих триграмм от `NAME_SIMILARITY`),
    либо короткое целиком входит в длинное: «Ташир» и «Ташир Пицца»,
    «Булочная Ф. Вольчека» и «Булочные Ф. Вольчека Питер». Второе правило
    не применяется к названиям с именем человека («Павел Владикавказ»
    входил бы в «Coffee Base Владикавказ») и требует хотя бы одно слово,
    которое не город и не «кофейня»."""
    if not a or not b:
        return False
    if a == b or name_similarity(a, b) >= NAME_SIMILARITY:
        return True
    if _has_person_name(a) or _has_person_name(b):
        return False
    sa, sb = _stems(a), _stems(b)
    short, long_ = (sa, sb) if len(sa) <= len(sb) else (sb, sa)
    return bool(short) and short <= long_ and bool(short - _GENERIC_STEMS)


@lru_cache(maxsize=4096)
def _name_forms(name: str) -> tuple[tuple[str, str], frozenset[str]]:
    """Название без скобок и с их текстом; основы слов — для быстрого отсева."""
    forms = (normalize_name(name), normalize_name(name, keep_brackets=True))
    return forms, frozenset(_stems(forms[1]))


def company_name_score(a: str, b: str) -> float:
    """Насколько похожи названия двух компаний: 0 — разные, 1 — одинаковые.
    Правила те же, что у дублей; им пользуется подбор папок на Диске."""
    forms_a, stems_a = _name_forms(a)
    forms_b, stems_b = _name_forms(b)
    if not stems_a & stems_b or _is_person_name(forms_a[0]) or _is_person_name(forms_b[0]):
        return 0.0
    return max(
        (max(name_similarity(u, v), 0.01) for u in forms_a for v in forms_b if names_match(u, v)),
        default=0.0,
    )


@dataclass(frozen=True)
class LeadKeys:
    """То, по чему сравниваются лиды, — без привязки к базе."""

    id: uuid.UUID
    company_name: str
    inn: str | None = None
    website: str | None = None
    phone_e164: str | None = None
    email_domain: str | None = None


@dataclass
class Pair:
    a: uuid.UUID
    b: uuid.UUID
    reasons: list[str] = field(default_factory=list)

    @property
    def strong(self) -> bool:
        return any(r != "name" for r in self.reasons)


def find_pairs(leads: list[LeadKeys]) -> list[Pair]:
    """Все похожие пары среди `leads`. Порядок причин: inn, site, phone,
    email, name. Пара (a, b) — с a < b по строке id."""
    pairs: dict[tuple[uuid.UUID, uuid.UUID], Pair] = {}

    def add(x: uuid.UUID, y: uuid.UUID, reason: str) -> None:
        key = (x, y) if str(x) < str(y) else (y, x)
        pair = pairs.setdefault(key, Pair(*key))
        if reason not in pair.reasons:
            pair.reasons.append(reason)

    strong_keys = (
        ("inn", lambda k: inn_digits(k.inn)),
        ("site", lambda k: site_domain(k.website)),
        ("phone", lambda k: k.phone_e164 or None),
        ("email", lambda k: k.email_domain or None),
    )
    for reason, key_of in strong_keys:
        groups: dict[str, list[uuid.UUID]] = {}
        for lead in leads:
            value = key_of(lead)
            if value:
                groups.setdefault(value, []).append(lead.id)
        for ids in groups.values():
            if 1 < len(ids) < CROWD:
                for x, y in combinations(ids, 2):
                    add(x, y, reason)

    # Название: сравниваем только лиды с общим словом от трёх букв (без
    # окончания) — иначе перебор всех пар на сотнях лидов.
    # Два варианта названия — без скобок и с их текстом; пара засчитывается
    # по лучшему.
    names = {
        lead.id: (
            normalize_name(lead.company_name),
            normalize_name(lead.company_name, keep_brackets=True),
        )
        for lead in leads
    }
    by_word: dict[str, list[uuid.UUID]] = {}
    for lead_id, (short, full) in names.items():
        if not full or _is_person_name(short or full):
            continue
        for word_stem in _stems(full):
            by_word.setdefault(word_stem, []).append(lead_id)
    compared: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for ids in by_word.values():
        for x, y in combinations(ids, 2):
            key = (x, y) if str(x) < str(y) else (y, x)
            if key in compared:
                continue
            compared.add(key)
            if any(names_match(u, v) for u, v in zip(names[x], names[y])):
                add(x, y, "name")

    order = {"inn": 0, "site": 1, "phone": 2, "email": 3, "name": 4}
    for pair in pairs.values():
        pair.reasons.sort(key=order.__getitem__)
    return list(pairs.values())


# ── выборка из базы ────────────────────────────────────────────────


def _visible(user: User, assigned_to: uuid.UUID | None) -> bool:
    if user.role in ("admin", "head"):
        return True
    return assigned_to is None or assigned_to == user.id


def pair_visible_to(user: User, a_owner: uuid.UUID | None, b_owner: uuid.UUID | None) -> bool:
    """Может ли человек видеть пару и распоряжаться ею."""
    if user.role in ("admin", "head"):
        return True
    return (
        _visible(user, a_owner)
        and _visible(user, b_owner)
        and user.id in (a_owner, b_owner)
    )


async def duplicate_pairs_for(db: AsyncSession, user: User) -> list[dict]:
    """Пары дублей, которые видит `user`, с краткой карточкой каждого лида."""
    from app.activity.models import Activity
    from app.pipelines.models import Stage

    live = and_(
        Lead.workspace_id == user.workspace_id,
        Lead.archived_at.is_(None),
        Lead.deleted_at.is_(None),
    )
    stmt = (
        select(Lead, Stage.name.label("stage_name"), User.name.label("owner_name"))
        .outerjoin(Stage, Stage.id == Lead.stage_id)
        .outerjoin(User, User.id == Lead.assigned_to)
        .where(live)
    )
    if user.role not in ("admin", "head"):
        stmt = stmt.where(or_(Lead.assigned_to == user.id, Lead.assigned_to.is_(None)))
    rows = (await db.execute(stmt)).all()
    by_id = {row.Lead.id: row for row in rows}

    keys = [
        LeadKeys(
            id=r.Lead.id,
            company_name=r.Lead.company_name,
            inn=r.Lead.inn,
            website=r.Lead.website,
            phone_e164=r.Lead.phone_e164,
            email_domain=r.Lead.email_domain_criterion,
        )
        for r in rows
    ]
    dismissed = {
        (lo, hi)
        for lo, hi in (
            await db.execute(
                select(
                    LeadDuplicateDismissal.lead_low_id, LeadDuplicateDismissal.lead_high_id
                ).where(LeadDuplicateDismissal.workspace_id == user.workspace_id)
            )
        ).all()
    }
    pairs = [
        p
        for p in find_pairs(keys)
        if _ordered(p.a, p.b) not in dismissed
        and pair_visible_to(user, by_id[p.a].Lead.assigned_to, by_id[p.b].Lead.assigned_to)
    ]
    if not pairs:
        return []

    ids = {p.a for p in pairs} | {p.b for p in pairs}
    counts = {
        lead_id: (open_tasks, comments)
        for lead_id, open_tasks, comments in (
            await db.execute(
                select(
                    Activity.lead_id,
                    func.count(
                        case(
                            (
                                and_(
                                    Activity.type == "task",
                                    Activity.task_done.is_(False),
                                    Activity.archived_at.is_(None),
                                ),
                                1,
                            )
                        )
                    ),
                    func.count(case((Activity.type == "comment", 1))),
                )
                .where(Activity.lead_id.in_(ids))
                .group_by(Activity.lead_id)
            )
        ).all()
    }

    def brief(lead_id: uuid.UUID) -> dict:
        row = by_id[lead_id]
        lead = row.Lead
        open_tasks, comments = counts.get(lead_id, (0, 0))
        return {
            "id": lead.id,
            "company_name": lead.company_name,
            "assigned_to": lead.assigned_to,
            "owner_name": row.owner_name,
            "stage_id": lead.stage_id,
            "stage_name": row.stage_name,
            "pipeline_id": lead.pipeline_id,
            "city": lead.city,
            "website": lead.website,
            "phone": lead.phone,
            "inn": lead.inn,
            "created_at": lead.created_at,
            "open_tasks_count": open_tasks,
            "comments_count": comments,
        }

    pairs.sort(key=lambda p: (not p.strong, by_id[p.a].Lead.company_name.lower()))
    return [
        {"a": brief(p.a), "b": brief(p.b), "reasons": p.reasons, "strong": p.strong}
        for p in pairs
    ]


def _ordered(x: uuid.UUID, y: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    return (x, y) if str(x) < str(y) else (y, x)


class PairNotFound(Exception):
    """Пары нет, лид не живой или человеку не виден — для него это одно и то же."""


async def dismiss_pair(
    db: AsyncSession, user: User, lead_a: uuid.UUID, lead_b: uuid.UUID
) -> None:
    """Запомнить, что два лида — разные клиенты."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    if lead_a == lead_b:
        raise PairNotFound
    owners = dict(
        (
            await db.execute(
                select(Lead.id, Lead.assigned_to).where(
                    Lead.id.in_((lead_a, lead_b)),
                    Lead.workspace_id == user.workspace_id,
                    Lead.archived_at.is_(None),
                    Lead.deleted_at.is_(None),
                )
            )
        ).all()
    )
    if len(owners) != 2 or not pair_visible_to(user, owners[lead_a], owners[lead_b]):
        raise PairNotFound
    lo, hi = _ordered(lead_a, lead_b)
    await db.execute(
        pg_insert(LeadDuplicateDismissal)
        .values(
            id=uuid.uuid4(),
            workspace_id=user.workspace_id,
            lead_low_id=lo,
            lead_high_id=hi,
            dismissed_by=user.id,
        )
        .on_conflict_do_nothing(index_elements=["lead_low_id", "lead_high_id"])
    )
