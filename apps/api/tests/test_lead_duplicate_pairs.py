"""Подсветка дублей в воронке: какие лиды считаются парой и кто её видит.

Без базы проверяется сам поиск (`find_pairs`), с базой — выдача
`GET /leads/duplicate-pairs`, права и «Это разные клиенты».
"""
from __future__ import annotations

import uuid

import pytest

from app.leads.duplicate_pairs import (
    CROWD,
    LeadKeys,
    find_pairs,
    normalize_name,
    site_domain,
)
from tests.conftest import POSTGRES_AVAILABLE

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")


def _k(name, **kw):
    return LeadKeys(id=uuid.uuid4(), company_name=name, **kw)


def _pair_names(leads, pairs):
    names = {lead.id: lead.company_name for lead in leads}
    return {frozenset((names[p.a], names[p.b])): p for p in pairs}


# --- поиск без базы ---------------------------------------------------------

def test_name_normalization_drops_legal_form_brackets_and_yo():
    assert normalize_name("ООО «Пятёрочка» (Pyaterochka)") == "пятерочка"
    assert normalize_name("Самбери, Хабаровск") == normalize_name("Самбери Хабаровск")
    assert normalize_name("Каро-фильм") == normalize_name("Каро Фильм")
    assert normalize_name("Самбери (Хабаровск)", keep_brackets=True) == "самбери хабаровск"


def test_site_domain_keeps_only_the_host_and_skips_directories():
    assert site_domain("https://www.5ka.ru/") == "5ka.ru"
    assert site_domain("5KA.ru/about") == "5ka.ru"
    assert site_domain("https://foodmarkets.ru/wholesale/view/47514") is None
    assert site_domain("vk.com/club1") is None
    assert site_domain("") is None


def test_real_spelling_variants_are_found_by_name():
    leads = [
        _k("Самбери, Хабаровск"), _k("Самбери Хабаровск"),
        _k("Пятёрочка"), _k("Пятёрочка (Pyaterochka)"),
        _k("Малина, Саратов"), _k("Сеть Малина Саратов"),
        _k("Surf Coffee"), _k("Правда Кофе"),
    ]
    found = _pair_names(leads, find_pairs(leads))
    assert frozenset(("Самбери, Хабаровск", "Самбери Хабаровск")) in found
    assert frozenset(("Пятёрочка", "Пятёрочка (Pyaterochka)")) in found
    assert frozenset(("Малина, Саратов", "Сеть Малина Саратов")) in found
    assert frozenset(("Surf Coffee", "Правда Кофе")) not in found
    pair = found[frozenset(("Пятёрочка", "Пятёрочка (Pyaterochka)"))]
    assert pair.reasons == ["name"] and not pair.strong


def test_short_name_inside_a_longer_one_is_a_match():
    leads = [
        _k("Булочная Ф. Вольчека"), _k("Булочные Ф. Вольчека Питер"),
        _k("Магнит (PJSC Magnit)"), _k("Магнит / Магнит Заряд"),
        _k("Павел Владикавказ"), _k("Coffee Base Владикавказ"),
        _k("Игорь Красноярск"), _k("Дмитрий Краснодар сеть кофеен"),
        _k("Кофейня"), _k("Глеб Липецк кофейня"),
    ]
    found = _pair_names(leads, find_pairs(leads))
    assert frozenset(("Булочная Ф. Вольчека", "Булочные Ф. Вольчека Питер")) in found
    assert frozenset(("Магнит (PJSC Magnit)", "Магнит / Магнит Заряд")) in found
    # имя человека и город — не клиент
    assert frozenset(("Павел Владикавказ", "Coffee Base Владикавказ")) not in found
    assert frozenset(("Игорь Красноярск", "Дмитрий Краснодар сеть кофеен")) not in found
    # общее слово «кофейня» — не клиент
    assert frozenset(("Кофейня", "Глеб Липецк кофейня")) not in found


def test_same_site_is_a_strong_match_even_with_different_names():
    leads = [_k("ООО «Крафт»", website="https://unicum.ru"), _k("Unicum", website="unicum.ru/")]
    (pair,) = find_pairs(leads)
    assert pair.reasons == ["site"]
    assert pair.strong


def test_phone_inn_and_email_domain_are_strong():
    leads = [
        _k("Альфа", phone_e164="+79990000001", inn="7701234567", email_domain="alfa.ru"),
        _k("Бета", phone_e164="+79990000001", inn="77 0123 4567", email_domain="alfa.ru"),
    ]
    (pair,) = find_pairs(leads)
    assert pair.reasons == ["inn", "phone", "email"]


def test_a_value_shared_by_a_crowd_is_ignored():
    names = ["Альфа", "Бета", "Гамма", "Дельта", "Эпсилон", "Зета", "Эта", "Тета"]
    leads = [_k(n, website="https://shop-directory.ru/x") for n in names[:CROWD]]
    assert find_pairs(leads) == []


def test_a_bare_first_name_is_not_a_client():
    leads = [_k("Александр"), _k("Александр"), _k("Александр Попков")]
    assert find_pairs(leads) == []


def test_bare_first_names_still_pair_on_phone():
    leads = [_k("Андрей", phone_e164="+79990000002"), _k("Андрей Курск", phone_e164="+79990000002")]
    (pair,) = find_pairs(leads)
    assert pair.reasons == ["phone"]


# --- выдача и права с базой -------------------------------------------------

@pytest.fixture
async def team(db, workspace):
    from tests.test_sec_028_boundaries import _lead, _user

    me = await _user(db, workspace.id, "manager", "Me")
    colleague = await _user(db, workspace.id, "manager", "Colleague")
    head = await _user(db, workspace.id, "head", "Head")
    mine = await _lead(db, workspace.id, me.id, "Самбери, Хабаровск")
    mine_too = await _lead(db, workspace.id, me.id, "Самбери Хабаровск")
    pooled = await _lead(db, workspace.id, None, "Самбери (Хабаровск)")
    theirs = await _lead(db, workspace.id, colleague.id, "Самбери Хабаровск!")
    alone = await _lead(db, workspace.id, me.id, "Совсем другой клиент")
    return type("Team", (), dict(
        me=me, colleague=colleague, head=head, mine=mine, mine_too=mine_too,
        pooled=pooled, theirs=theirs, alone=alone,
    ))


def _ids(res):
    return {frozenset((row["a"]["id"], row["b"]["id"])) for row in res.json()}


def _p(x, y):
    return frozenset((str(x.id), str(y.id)))


@skip_no_pg
@pytest.mark.asyncio
async def test_manager_sees_own_pairs_and_pool_copies_but_not_colleagues(db, team):
    from tests.test_sec_028_boundaries import call

    res = await call(db, team.me, "GET", "/leads/duplicate-pairs")
    assert res.status_code == 200, res.text
    assert _ids(res) == {
        _p(team.mine, team.mine_too), _p(team.mine, team.pooled), _p(team.mine_too, team.pooled),
    }
    assert str(team.theirs.id) not in res.text


@skip_no_pg
@pytest.mark.asyncio
async def test_head_sees_every_pair(db, team):
    from tests.test_sec_028_boundaries import call

    res = await call(db, team.head, "GET", "/leads/duplicate-pairs")
    assert res.status_code == 200, res.text
    assert _p(team.mine, team.theirs) in _ids(res)
    assert _p(team.pooled, team.theirs) in _ids(res)
    assert len(_ids(res)) == 6  # четыре лида «Самбери» — все пары между ними


@skip_no_pg
@pytest.mark.asyncio
async def test_brief_carries_stage_owner_and_counts(db, team):
    from tests.test_sec_028_boundaries import call

    res = await call(db, team.me, "GET", "/leads/duplicate-pairs")
    row = next(r for r in res.json() if {r["a"]["id"], r["b"]["id"]} == {str(team.mine.id), str(team.pooled.id)})
    mine = row["a"] if row["a"]["id"] == str(team.mine.id) else row["b"]
    assert mine["owner_name"] == "Me"
    assert mine["open_tasks_count"] == 0
    assert row["reasons"] == ["name"]
    assert row["strong"] is False


@skip_no_pg
@pytest.mark.asyncio
async def test_dismissed_pair_is_no_longer_shown(db, team):
    from tests.test_sec_028_boundaries import call

    res = await call(
        db, team.me, "POST", "/leads/duplicate-pairs/dismiss",
        {"lead_ids": [str(team.mine_too.id), str(team.mine.id)]},
    )
    assert res.status_code == 204, res.text
    again = await call(
        db, team.me, "POST", "/leads/duplicate-pairs/dismiss",
        {"lead_ids": [str(team.mine.id), str(team.mine_too.id)]},
    )
    assert again.status_code == 204, again.text  # повтор не ломается
    res = await call(db, team.me, "GET", "/leads/duplicate-pairs")
    assert _p(team.mine, team.mine_too) not in _ids(res)
    assert _p(team.mine, team.pooled) in _ids(res)


@skip_no_pg
@pytest.mark.asyncio
async def test_manager_cannot_dismiss_a_pair_with_a_colleagues_lead(db, team):
    from tests.test_sec_028_boundaries import call

    res = await call(
        db, team.me, "POST", "/leads/duplicate-pairs/dismiss",
        {"lead_ids": [str(team.mine.id), str(team.theirs.id)]},
    )
    assert res.status_code == 404, res.text


@skip_no_pg
@pytest.mark.asyncio
async def test_merged_copy_drops_out_of_pairs(db, team):
    from tests.test_sec_028_boundaries import call

    merged = await call(
        db, team.me, "POST", f"/leads/{team.mine.id}/merge",
        {"duplicate_ids": [str(team.pooled.id)]},
    )
    assert merged.status_code == 200, merged.text
    res = await call(db, team.me, "GET", "/leads/duplicate-pairs")
    assert str(team.pooled.id) not in res.text
