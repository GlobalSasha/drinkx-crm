"""Кто может открыть этот лид и его дочерние записи.

Правило одно на всё приложение: руководитель и админ читают любой лид своего
рабочего пространства, менеджер — тот, что закреплён за ним, и тот, где он
участник (`lead_participants`). Чужой лид и лид другого пространства
неотличимы: и там и там 404, потому что 403 сам по себе подтверждает, что
такой лид существует.

Участник видит всё, но меняет немногое: комментарии, звонки, свои задачи и
файлы (`_PARTICIPANT_WRITES`), а ещё может сам выйти из лида. Этап, поля,
контакты, КП, передачу и закрытие меняет только ответственный — участнику на
это 403: лид он и так видит, скрывать нечего.

Живёт отдельным модулем, а не внутри `app/leads/routers.py`, потому что
пользователей у правила двое: сам роутер `/leads` и `/leads/{id}/tasks` из
`app/activity/routers.py`. Второй подключается отдельно от первого, поэтому
страж роутера `/leads` на него не распространялся, и менеджер мог прочитать
задачи чужого лида, зная его UUID (аудит G5, ревью).
"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import current_user
from app.auth.models import User
from app.db import get_db


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")


def _participant_forbidden() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Это меняет только ответственный за лид",
    )


# Что участник может менять в чужом лиде: (метод, конец шаблона маршрута).
# Остальные права на запись проверяет сам обработчик — задачу трогает её
# автор или исполнитель, комментарий правит автор.
_PARTICIPANT_WRITES = (
    ("POST", "/leads/{lead_id}/activities"),
    ("POST", "/leads/{lead_id}/activities/{activity_id}/complete-task"),
    ("POST", "/leads/{lead_id}/activities/{activity_id}/reopen-task"),
    ("PATCH", "/leads/{lead_id}/activities/{activity_id}"),
    ("PATCH", "/leads/{lead_id}/activities/{activity_id}/comment"),
    ("DELETE", "/leads/{lead_id}/activities/{activity_id}"),
    ("POST", "/leads/{lead_id}/activities/{activity_id}/restore"),
    ("POST", "/leads/{lead_id}/feed/ask-blake"),
    ("POST", "/leads/{lead_id}/inbox/call"),
    ("POST", "/leads/{lead_id}/files"),
    ("POST", "/leads/{lead_id}/drive/files"),
    ("POST", "/leads/{lead_id}/tasks/{task_id}/files"),
    ("DELETE", "/leads/{lead_id}/participants/{user_id}"),
)


# Единственные маршруты, которым нужен лид из корзины.
_TRASH_ROUTES = (
    ("POST", "/leads/{lead_id}/restore"),
    ("DELETE", "/leads/{lead_id}/permanent"),
)


def may_access_lead(user: User, lead, *, participant: bool = False) -> bool:
    """Одно правило на всё приложение, в виде чистой функции.

    `participant` — состоит ли пользователь в участниках лида; узнаёт это
    вызывающий (`is_participant`), чтобы функция оставалась чистой."""
    if lead is None or lead.workspace_id != user.workspace_id:
        return False
    if user.role in ("admin", "head"):
        return True
    return lead.assigned_to == user.id or participant


def may_manage_lead(user: User, lead) -> bool:
    """Менять лид целиком: ответственный, руководитель или админ."""
    if lead is None or lead.workspace_id != user.workspace_id:
        return False
    return user.role in ("admin", "head") or lead.assigned_to == user.id


async def is_participant(db: AsyncSession, *, lead_id, user_id) -> bool:
    from app.leads.models import LeadParticipant

    row = await db.execute(
        select(LeadParticipant.id).where(
            LeadParticipant.lead_id == lead_id, LeadParticipant.user_id == user_id
        )
    )
    return row.first() is not None


async def ensure_lead_access(
    db: AsyncSession,
    *,
    lead_id,
    user: User,
    write: bool = False,
    allow_trashed: bool = False,
):
    """Проверка доступа к лиду для обработчиков, которым путь к нему даёт
    не сам путь, а дочерний объект.

    Страж роутера закрывает маршруты вида `/leads/{lead_id}/…`. Но у части
    маршрутов в пути только идентификатор дочерней записи — КП, файла,
    активности, — и тогда лид достаётся из неё, а право на него надо
    проверить отдельно. Иначе достаточно знать UUID КП, чтобы прочитать и
    переписать его, минуя карточку.

    Возвращает лид, если доступ есть. Иначе 404: «нет такого» и «есть, но
    не ваш» должны отвечать одинаково. `write=True` — запрос что-то меняет:
    участнику на это 403, менять может только ответственный.

    Лид в корзине для всех маршрутов «не найден»: раньше его можно было
    двигать по этапам, передавать, править сделку и контакты, пока он лежал
    удалённым (BUG-31). `allow_trashed=True` — только для восстановления и
    окончательного удаления.
    """
    from app.leads.repositories import get_by_id

    if lead_id is None:
        return None
    lead = await get_by_id(db, lead_id, user.workspace_id)
    if lead is not None and lead.deleted_at is not None and not allow_trashed:
        raise _not_found()
    if may_manage_lead(user, lead):
        return lead
    if lead is not None and await is_participant(db, lead_id=lead.id, user_id=user.id):
        if write:
            raise _participant_forbidden()
        return lead
    raise _not_found()


async def lead_access_guard(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> None:
    """Страж уровня роутера: каждый нынешний и будущий маршрут с `{lead_id}`
    закрыт по построению, а не потому, что кто-то не забыл дописать проверку
    в обработчике."""
    lead_id = request.path_params.get("lead_id")
    if lead_id is None:
        # Роутер может нести и маршруты без лида в пути (например,
        # `/api/quotes/{quote_id}`). Их закрывает не этот страж, а проверка
        # по владельцу дочернего объекта в самом обработчике.
        return
    try:
        lead_uuid = UUID(str(lead_id))
    except ValueError:
        raise _not_found()
    # Руководитель и админ раньше проходили здесь без единого запроса: их
    # пропускали, полагаясь на то, что обработчик сам сузит выборку
    # пространством. Большинство обработчиков так и делает, но не все —
    # `/leads/{id}/inbox` отдавал переписку админу ЧУЖОГО пространства
    # (аудит SEC-01-L). Теперь пространство проверяется для всех ролей:
    # один лишний запрос против межпространственной утечки.
    # Only the main card and self-claim may read a free lead. Child routes
    # retain the existing ownership rule, including GET files/tasks/AI results.
    route_path = getattr(request.scope.get("route"), "path", "")
    pool_operation = (
        (request.method == "GET" and route_path.endswith("/leads/{lead_id}"))
        or (request.method == "POST" and route_path.endswith("/leads/{lead_id}/claim"))
    )
    if pool_operation and user.role == "manager" and user.can_access_lead_pool:
        from app.leads.repositories import get_by_id

        lead = await get_by_id(db, lead_uuid, user.workspace_id)
        if (lead is not None and lead.deleted_at is None
                and lead.assignment_status == "pool" and lead.assigned_to is None):
            return
    write = request.method not in ("GET", "HEAD") and not any(
        request.method == method and route_path.endswith(tail)
        for method, tail in _PARTICIPANT_WRITES
    )
    allow_trashed = any(
        request.method == method and route_path.endswith(tail)
        for method, tail in _TRASH_ROUTES
    )
    await ensure_lead_access(
        db, lead_id=lead_uuid, user=user, write=write, allow_trashed=allow_trashed
    )
