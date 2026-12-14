"""BUG-48: `POST /notifications/push/subscription` — одна атомарная запись.

Раньше роутер сначала искал строку по `endpoint`, потом вставлял новую. Две
вкладки, подписавшиеся одновременно, обе не находили строку, и вторая
вставка падала на UNIQUE(endpoint) с ответом 500. Теперь INSERT … ON
CONFLICT: повторная подписка того же устройства обновляет строку на месте.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from tests.conftest import POSTGRES_AVAILABLE

pytestmark = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="Requires Postgres")

ENDPOINT = "https://fcm.googleapis.com/fcm/send/device-1"


def _body(endpoint: str = ENDPOINT, p256dh: str = "k" * 20):
    from app.notifications.schemas import PushSubscriptionIn

    return PushSubscriptionIn(endpoint=endpoint, keys={"p256dh": p256dh, "auth": "a" * 16})


def _request(agent: str = "Chrome"):
    req = MagicMock()
    req.headers = {"user-agent": agent}
    return req


async def _subscribe(db, user, body, agent: str = "Chrome"):
    from app.notifications.routers import push_subscribe

    # Роутер коммитит; в тестах сессия общая и откатывается после теста.
    with patch.object(db, "commit", db.flush):
        await push_subscribe(body=body, request=_request(agent), db=db, user=user)


async def _rows(db):
    from sqlalchemy import select

    from app.notifications.models import PushSubscription

    return (
        (await db.execute(select(PushSubscription).execution_options(populate_existing=True)))
        .scalars()
        .all()
    )


async def test_same_device_twice_updates_in_place(db, workspace, user):
    await _subscribe(db, user, _body())
    await _subscribe(db, user, _body(p256dh="n" * 20), agent="Chrome 2")

    rows = [r for r in await _rows(db) if r.endpoint == ENDPOINT]
    assert len(rows) == 1
    assert rows[0].p256dh == "n" * 20
    assert rows[0].user_agent == "Chrome 2"


async def test_shared_phone_moves_device_to_the_new_account(db, workspace, user, admin_user):
    await _subscribe(db, user, _body())
    await _subscribe(db, admin_user, _body())

    rows = [r for r in await _rows(db) if r.endpoint == ENDPOINT]
    assert len(rows) == 1
    assert rows[0].user_id == admin_user.id


async def test_two_tabs_at_once_is_not_a_500(db, workspace, user):
    """Гонка двух вкладок: соседняя вставила строку, а эта её ещё не видит.

    Воспроизводим так: строка уже в базе, но первый SELECT роутера (если он
    вообще есть) получает пустой ответ — как вкладка, чья проверка прошла
    раньше чужой вставки. Старый код после этого вставлял дубль и падал на
    UNIQUE(endpoint); атомарная запись SELECT не делает и обновляет строку.
    """
    from sqlalchemy import Select, false, select

    from app.notifications.models import PushSubscription

    db.add(PushSubscription(workspace_id=workspace.id, user_id=user.id, endpoint=ENDPOINT,
                            p256dh="o" * 20, auth="a" * 16))
    await db.flush()

    real_execute = db.execute
    raced = False

    async def racing_execute(stmt, *args, **kwargs):
        nonlocal raced
        if isinstance(stmt, Select) and not raced:
            raced = True
            return await real_execute(select(PushSubscription).where(false()))
        return await real_execute(stmt, *args, **kwargs)

    with patch.object(db, "execute", racing_execute):
        await _subscribe(db, user, _body(p256dh="z" * 20))
    rows = [r for r in await _rows(db) if r.endpoint == ENDPOINT]
    assert [r.p256dh for r in rows] == ["z" * 20]


async def test_devices_beyond_the_cap_drop_the_stalest(db, workspace, user):
    from app.notifications.models import PushSubscription
    from app.notifications.routers import PUSH_DEVICES_PER_USER

    long_ago = datetime.now(timezone.utc) - timedelta(days=365)
    old = [
        PushSubscription(workspace_id=workspace.id, user_id=user.id,
                         endpoint=f"https://fcm.googleapis.com/fcm/send/old-{i}",
                         p256dh="k" * 20, auth="a" * 16,
                         updated_at=long_ago + timedelta(days=i))
        for i in range(PUSH_DEVICES_PER_USER)
    ]
    db.add_all(old)
    await db.flush()

    await _subscribe(db, user, _body(f"https://fcm.googleapis.com/fcm/send/{uuid.uuid4().hex}"))

    mine = [r for r in await _rows(db) if r.user_id == user.id]
    assert len(mine) == PUSH_DEVICES_PER_USER
    endpoints = {r.endpoint for r in mine}
    assert old[0].endpoint not in endpoints  # самое давнее ушло
    assert old[-1].endpoint in endpoints


async def test_cap_never_touches_other_people(db, workspace, user, admin_user):
    from app.notifications.models import PushSubscription
    from app.notifications.routers import PUSH_DEVICES_PER_USER

    long_ago = datetime.now(timezone.utc) - timedelta(days=365)
    db.add_all([
        PushSubscription(workspace_id=workspace.id, user_id=admin_user.id,
                         endpoint=f"https://fcm.googleapis.com/fcm/send/admin-{i}",
                         p256dh="k" * 20, auth="a" * 16, updated_at=long_ago)
        for i in range(PUSH_DEVICES_PER_USER)
    ])
    await db.flush()

    await _subscribe(db, user, _body())

    rows = await _rows(db)
    assert sum(r.user_id == admin_user.id for r in rows) == PUSH_DEVICES_PER_USER
    assert sum(r.user_id == user.id for r in rows) == 1
