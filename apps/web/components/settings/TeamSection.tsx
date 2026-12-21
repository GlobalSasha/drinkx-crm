"use client";
import Link from "next/link";
// TeamSection — Sprint 2.4 G1.
//
// Renders the workspace's users + pending invites as a single table.
// All roles can read. Admin + head see the «+ Пригласить» CTA — a head
// hires their own team, but only an admin may hand out the admin role
// (the backend refuses it either way, this just hides the dead option).
// The inline role dropdown and «Отключить» stay admin-only. Friendly
// modals consume the backend's structured errors:
//   - 502 {code: invite_send_failed}  → «retry later»
//   - 409 {code: last_admin}          → «promote someone else first»
//   - 403 {code: role_escalation}     → «only an admin grants admin»
import { useState } from "react";
import { Loader2, Mail, Plus, Shield, UserCircle2, UserX, X } from "lucide-react";

import { Modal } from "@/components/ui/Modal";
import { Button } from "@/components/ui/Button";
import { LoadingState } from "@/components/ui/LoadingState";
import { T } from "@/lib/design-system";
import { ApiError } from "@/lib/api-client";
import { relativeTime as relativeTimeBase } from "@/lib/relative-time";
import { useMe } from "@/lib/hooks/use-me";
import {
  useChangeUserRole,
  useChangeLeadPoolAccess,
  useDeleteUser,
  useInviteUser,
  useReactivateUser,
  useUserInvites,
  useUsers,
} from "@/lib/hooks/use-users";
import type {
  UserInviteIn,
  UserInviteOut,
  UserListItemOut,
} from "@/lib/types";

const ROLE_LABEL: Record<string, string> = {
  admin: "Админ",
  head: "Руководитель",
  manager: "Менеджер",
};
const ROLE_OPTIONS: ("admin" | "head" | "manager")[] = ["admin", "head", "manager"];

function relativeTime(iso: string | null): string {
  if (!iso) return "—";
  return relativeTimeBase(iso) || "—";
}

export function TeamSection() {
  const meQuery = useMe();
  const usersQuery = useUsers();
  const invitesQuery = useUserInvites();

  const isAdmin = meQuery.data?.role === "admin";
  const isAdminOrHead = isAdmin || meQuery.data?.role === "head";
  const allUsers = usersQuery.data?.items ?? [];
  const users = allUsers.filter((u) => !u.deactivated_at);
  const disabledUsers = allUsers.filter((u) => !!u.deactivated_at);
  const reactivate = useReactivateUser();
  const [reactivateError, setReactivateError] = useState<string | null>(null);
  const invites = invitesQuery.data ?? [];
  // Show pending invites only — accepted ones already have a User row.
  const pendingInvites = invites.filter((i) => !i.accepted_at);

  const [inviteOpen, setInviteOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<UserListItemOut | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const del = useDeleteUser();

  function performDelete() {
    if (!deleteTarget) return;
    setDeleteError(null);
    del.mutate(deleteTarget.id, {
      onSuccess: () => {
        setDeleteTarget(null);
      },
      onError: (err: ApiError) => {
        const detail =
          err.body && typeof err.body === "object"
            ? (err.body as { detail?: unknown }).detail
            : null;
        const code =
          detail && typeof detail === "object" && "code" in (detail as object)
            ? (detail as { code: string }).code
            : null;
        if (code === "cannot_delete_self") {
          setDeleteError("Нельзя отключить себя.");
        } else if (code === "last_admin") {
          setDeleteError(
            "Нельзя отключить последнего администратора — сначала повысьте кого-то ещё.",
          );
        } else {
          setDeleteError(
            typeof detail === "string"
              ? detail
              : "Не удалось отключить сотрудника.",
          );
        }
      },
    });
  }

  if (usersQuery.isLoading) {
    return (
      <LoadingState />
    );
  }

  if (usersQuery.isError) {
    return (
      <p className="text-sm text-rose py-8 text-center">
        Не удалось загрузить команду. Попробуйте позже.
      </p>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="type-card-title">Команда</h2>
          <p className="text-xs text-brand-muted mt-0.5">
            Все пользователи общего workspace. Приглашать новых
            сотрудников может админ и руководитель; менять роли — админ.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {isAdminOrHead && (
            <Link
              // eslint-disable-next-line @typescript-eslint/no-explicit-any
              href={"/team" as any}
              className={`inline-flex items-center gap-1.5 type-label text-brand-muted hover:text-brand-primary transition-colors`}
            >
              Дашборд →
            </Link>
          )}
          {isAdminOrHead && (
            <Button onClick={() => setInviteOpen(true)}>
              <Plus size={14} />
              Пригласить
            </Button>
          )}
        </div>
      </div>

      {/* Users table */}
      <div className="bg-white border border-brand-border rounded-card overflow-hidden overflow-x-auto">
        <table className="w-full min-w-xl text-left">
          <thead className="bg-brand-bg/60">
            <tr className="border-b border-brand-border">
              <th className={`px-4 py-2.5 type-table-header text-brand-muted`}>
                Имя / Email
              </th>
              <th className={`px-4 py-2.5 type-table-header text-brand-muted w-40`}>
                Роль
              </th>
              <th className={`px-4 py-2.5 type-table-header text-brand-muted w-36`}>
                Последний вход
              </th>
              <th className={`px-4 py-2.5 type-table-header text-brand-muted`}>
                Доступ к базе лидов
              </th>
              {isAdmin && (
                <th className={`px-4 py-2.5 type-table-header text-brand-muted w-16`}>
                  {/* actions */}
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {users.length === 0 && (
              <tr>
                <td colSpan={isAdmin ? 5 : 4} className="px-4 py-12 text-center">
                  <p className="text-sm text-brand-muted">
                    Пользователей нет — это аномалия, как минимум вы
                    должны быть в списке.
                  </p>
                </td>
              </tr>
            )}
            {users.map((u) => (
              <UserRow
                key={u.id}
                user={u}
                editableRole={isAdmin && u.id !== meQuery.data?.id}
                canManagePoolAccess={isAdminOrHead}
                canDelete={isAdmin && u.id !== meQuery.data?.id}
                onRequestDelete={(target) => {
                  setDeleteError(null);
                  setDeleteTarget(target);
                }}
              />
            ))}
          </tbody>
        </table>
      </div>

      {/* Отключённые сотрудники: не входят в CRM, имя в истории сохранено */}
      {disabledUsers.length > 0 && (
        <div>
          <h3 className="type-label text-brand-muted mb-2">Отключённые</h3>
          <div className="bg-white border border-brand-border rounded-card overflow-hidden">
            <ul>
              {disabledUsers.map((u) => (
                <li
                  key={u.id}
                  className="flex flex-wrap items-center gap-3 px-4 py-3 border-b border-brand-border last:border-0"
                >
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-semibold text-brand-muted truncate">
                      {u.name || "—"}
                    </p>
                    <p className={`${T.mono} text-brand-muted truncate`}>
                      {u.email} · отключён {relativeTime(u.deactivated_at ?? null)}
                    </p>
                  </div>
                  {isAdmin && (
                    <Button
                      type="button"
                      variant="ghost"
                      disabled={reactivate.isPending}
                      onClick={() => {
                        setReactivateError(null);
                        reactivate.mutate(u.id, {
                          onError: () =>
                            setReactivateError("Не удалось вернуть доступ. Попробуйте ещё раз."),
                        });
                      }}
                    >
                      Вернуть доступ
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          </div>
          {reactivateError && (
            <p role="alert" className="text-xs text-rose mt-2">{reactivateError}</p>
          )}
        </div>
      )}

      {/* Pending invites */}
      {pendingInvites.length > 0 && (
        <div>
          <h3 className="type-label text-brand-muted mb-2">
            Ожидают принятия приглашения
          </h3>
          <div className="bg-white border border-brand-border rounded-card overflow-hidden overflow-x-auto">
            <table className="w-full min-w-md text-left">
              <thead className="bg-brand-bg/60">
                <tr className="border-b border-brand-border">
                  <th className={`px-4 py-2.5 type-table-header text-brand-muted`}>
                    Email
                  </th>
                  <th className={`px-4 py-2.5 type-table-header text-brand-muted w-44`}>
                    Предложенная роль
                  </th>
                  <th className={`px-4 py-2.5 type-table-header text-brand-muted w-36`}>
                    Приглашён
                  </th>
                </tr>
              </thead>
              <tbody>
                {pendingInvites.map((i) => (
                  <tr
                    key={i.id}
                    className="border-b border-brand-border last:border-0"
                  >
                    <td className="px-4 py-3 align-middle">
                      <div className="flex items-center gap-2">
                        <Mail size={13} className="text-brand-muted shrink-0" />
                        <span className="text-sm text-brand-primary">{i.email}</span>
                      </div>
                    </td>
                    <td className="px-4 py-3 align-middle">
                      <span className="text-xs text-brand-muted">
                        {ROLE_LABEL[i.suggested_role] ?? i.suggested_role}
                      </span>
                    </td>
                    <td className="px-4 py-3 align-middle">
                      <span className="text-xs text-brand-muted">
                        {relativeTime(i.created_at)}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <InviteModal
        open={inviteOpen}
        canGrantAdmin={isAdmin}
        onClose={() => setInviteOpen(false)}
      />
      {deleteTarget && (
        <DeleteUserModal
          name={deleteTarget.name || deleteTarget.email}
          busy={del.isPending}
          error={deleteError}
          onCancel={() => {
            setDeleteTarget(null);
            setDeleteError(null);
          }}
          onConfirm={performDelete}
        />
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// User row — name + role dropdown + last login
// ---------------------------------------------------------------------------

function UserRow({
  user,
  editableRole,
  canManagePoolAccess,
  canDelete,
  onRequestDelete,
}: {
  user: UserListItemOut;
  editableRole: boolean;
  canManagePoolAccess: boolean;
  canDelete: boolean;
  onRequestDelete: (u: UserListItemOut) => void;
}) {
  const change = useChangeUserRole();
  const poolAccess = useChangeLeadPoolAccess();
  const [poolAccessError, setPoolAccessError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  function onRoleChange(newRole: string) {
    if (newRole === user.role) return;
    setError(null);
    change.mutate(
      { id: user.id, body: { role: newRole as "admin" | "head" | "manager" } },
      {
        onError: (err: ApiError) => {
          const detail =
            err.body && typeof err.body === "object"
              ? (err.body as { detail?: unknown }).detail
              : null;
          if (
            detail &&
            typeof detail === "object" &&
            "code" in (detail as object) &&
            (detail as { code: string }).code === "last_admin"
          ) {
            setError(
              (detail as { message: string }).message ??
                "Это последний админ — повысьте кого-то ещё.",
            );
          } else {
            setError(
              typeof detail === "string"
                ? detail
                : "Не удалось сменить роль",
            );
          }
        },
      },
    );
  }

  const initial = (user.name || user.email).slice(0, 1).toUpperCase();

  return (
    <tr className="border-b border-brand-border last:border-0 hover:bg-brand-bg/40 transition-colors">
      <td className="px-4 py-3 align-middle">
        <div className="flex items-center gap-2">
          <div className="w-7 h-7 rounded-full bg-brand-soft flex items-center justify-center shrink-0">
            <span className="text-xs font-semibold text-brand-accent">{initial}</span>
          </div>
          <div className="min-w-0">
            <p className="text-sm font-semibold text-brand-primary truncate">
              {user.name || "—"}
            </p>
            <p className={`${T.mono} text-brand-muted truncate`}>
              {user.email}
            </p>
          </div>
        </div>
      </td>
      <td className="px-4 py-3 align-middle">
        {editableRole ? (
          <div className="flex items-center gap-2">
            <select
              value={user.role}
              onChange={(e) => onRoleChange(e.target.value)}
              disabled={change.isPending}
              className="px-2 py-1 text-xs bg-white border border-brand-border rounded-lg outline-none focus:border-brand-accent/40 transition-colors disabled:opacity-40"
            >
              {ROLE_OPTIONS.map((r) => (
                <option key={r} value={r}>
                  {ROLE_LABEL[r]}
                </option>
              ))}
            </select>
            {change.isPending && (
              <Loader2 size={12} className="animate-spin text-brand-muted" />
            )}
          </div>
        ) : (
          <span className="inline-flex items-center gap-1 text-xs text-brand-muted">
            {user.role === "admin" ? (
              <Shield size={11} className="text-brand-accent" />
            ) : (
              <UserCircle2 size={11} className="text-brand-muted" />
            )}
            {ROLE_LABEL[user.role] ?? user.role}
          </span>
        )}
        {error && (
          <p className="text-xs text-rose mt-1 leading-tight">
            {error}
          </p>
        )}
      </td>
      <td className="px-4 py-3 align-middle">
        <span className="type-caption text-brand-muted">
          {relativeTime(user.last_login_at)}
        </span>
      </td>
      <td className="px-4 py-3 align-middle">
        {user.role !== "manager" ? (
          <span className="text-xs text-brand-muted">Всегда доступна</span>
        ) : canManagePoolAccess ? (
          <div>
            <button
              type="button"
              role="switch"
              aria-checked={!!user.can_access_lead_pool}
              aria-label={`Доступ к базе лидов: ${user.name || user.email}`}
              aria-busy={poolAccess.isPending}
              disabled={poolAccess.isPending}
              onClick={() => {
                setPoolAccessError(null);
                poolAccess.mutate({ id: user.id, can_access_lead_pool: !user.can_access_lead_pool }, {
                  onError: () => setPoolAccessError("Не удалось изменить доступ. Попробуйте ещё раз."),
                });
              }}
              className="inline-flex min-h-12 items-center gap-2 rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent disabled:opacity-50"
            >
              <span aria-hidden="true" className={`flex h-6 w-12 items-center rounded-full px-1 transition-colors ${user.can_access_lead_pool ? "bg-brand-accent" : "bg-brand-border"}`}>
                <span className={`h-4 w-4 rounded-full bg-white transition-transform ${user.can_access_lead_pool ? "translate-x-6" : ""}`} />
              </span>
              <span className="text-xs text-brand-muted">{poolAccess.isPending ? "Сохраняем…" : user.can_access_lead_pool ? "Включён" : "Выключен"}</span>
            </button>
            {poolAccessError && <p role="alert" className="text-xs text-rose mt-1">{poolAccessError}</p>}
          </div>
        ) : (
          <span className="text-xs text-brand-muted">{user.can_access_lead_pool ? "Включён" : "Выключен"}</span>
        )}
      </td>
      {canDelete && (
        <td className="px-4 py-3 align-middle text-right">
          <button
            type="button"
            onClick={() => onRequestDelete(user)}
            className="p-1.5 text-brand-muted hover:text-rose hover:bg-rose/5 rounded-lg transition-colors"
            aria-label="Отключить сотрудника"
            title="Отключить"
          >
            <UserX size={14} />
          </button>
        </td>
      )}
    </tr>
  );
}

function DeleteUserModal({
  name,
  busy,
  error,
  onConfirm,
  onCancel,
}: {
  name: string;
  busy: boolean;
  error: string | null;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <Modal open onClose={onCancel} title={`Отключить ${name}?`}>
        <h3 className="type-card-title text-brand-primary mb-2">
          Отключить {name}?
        </h3>
        <p className="text-sm text-brand-muted mb-5">
          Сотрудник больше не сможет войти в CRM. Его лиды в работе вернутся
          в базу, открытые задачи по ним перейдут тем, кому достанутся лиды.
          Имя в истории сохранится. Доступ можно вернуть в разделе
          «Отключённые».
        </p>
        {error && (
          <p className="text-xs text-rose mb-3 bg-rose/5 rounded-lg px-3 py-2">
            {error}
          </p>
        )}
        <div className="flex items-center justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onCancel} disabled={busy}>
            Отмена
          </Button>
          <Button
            type="button"
            variant="destructive"
            onClick={onConfirm}
            disabled={busy}
          >
            {busy && <Loader2 size={13} className="animate-spin" />}
            Отключить
          </Button>
        </div>
    </Modal>
  );
}

// ---------------------------------------------------------------------------
// Invite modal
// ---------------------------------------------------------------------------

export function InviteModal({
  open,
  canGrantAdmin,
  onClose,
}: {
  open: boolean;
  /** Only an admin may invite someone as admin (enforced server-side). */
  canGrantAdmin: boolean;
  onClose: () => void;
}) {
  const [email, setEmail] = useState("");
  const [role, setRole] =
    useState<"admin" | "head" | "manager">("manager");
  const roleOptions = canGrantAdmin
    ? ROLE_OPTIONS
    : ROLE_OPTIONS.filter((r) => r !== "admin");
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState<UserInviteOut["email_outcome"] | false>(false);

  const invite = useInviteUser();
  const busy = invite.isPending;

  if (!open) return null;

  function handleSend() {
    setError(null);
    const trimmed = email.trim();
    if (!trimmed) {
      setError("Почта обязательна");
      return;
    }
    const body: UserInviteIn = { email: trimmed, role };
    invite.mutate(body, {
      onSuccess: (created) => {
        setSent(created.email_outcome ?? "invited");
        setEmail("");
      },
      onError: (err: ApiError) => {
        const detail =
          err.body && typeof err.body === "object"
            ? (err.body as { detail?: unknown }).detail
            : null;
        if (
          detail &&
          typeof detail === "object" &&
          "code" in (detail as object)
        ) {
          // invite_send_failed (502) and role_escalation (403) both
          // arrive as {code, message} — show the backend's wording.
          setError(
            (detail as { message?: string }).message ??
              "Не удалось отправить приглашение. Попробуйте позже.",
          );
        } else {
          setError(
            typeof detail === "string"
              ? detail
              : "Не удалось отправить приглашение",
          );
        }
      },
    });
  }

  function handleClose() {
    if (busy) return;
    setEmail("");
    setRole("manager");
    setError(null);
    setSent(false);
    onClose();
  }

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title="Пригласить пользователя"
      dismissOnBackdrop={!busy}
    >
      <div className="-m-6">
          <div className="px-6 py-4 border-b border-brand-border flex items-start justify-between gap-4">
            <div>
              <div className="type-label text-brand-muted">
                Команда
              </div>
              <h2 className="type-card-title text-brand-primary mt-0.5">
                Пригласить пользователя
              </h2>
            </div>
            <button
              onClick={handleClose}
              disabled={busy}
              className="shrink-0 p-1.5 -mr-1.5 rounded-lg text-brand-muted hover:bg-brand-bg hover:text-brand-primary transition-colors disabled:opacity-40"
              aria-label="Закрыть"
            >
              <X size={16} />
            </button>
          </div>

          <div className="px-6 py-5 space-y-4">
            {sent ? (
              <div className="text-center py-4">
                <Mail size={28} className="mx-auto text-brand-accent mb-2" />
                <p className="text-sm font-semibold text-brand-primary">
                  {sent === "not_sent" ? "Доступ открыт" : "Письмо отправлено"}
                </p>
                <p className="text-xs text-brand-muted mt-1">
                  {sent === "invited" &&
                    "Пользователь получит письмо со ссылкой для входа и войдёт с выбранной ролью. Ссылка живёт 14 дней — если не успел, пригласите ещё раз."}
                  {sent === "sign_in_link" &&
                    "У этого человека уже был аккаунт — он пробовал войти раньше. Приглашение мы записали, а ему отправили ссылку для входа. Роль получит выбранную."}
                  {sent === "not_sent" &&
                    "У этого человека уже был аккаунт, и письмо отправить не вышло. Доступ всё равно открыт: пусть просто зайдёт на сайт и войдёт со своей почты — получит выбранную роль."}
                </p>
              </div>
            ) : (
              <>
                <div>
                  <label className="block type-label text-brand-muted mb-1.5">
                    Email
                  </label>
                  <input
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="manager@drinkx.tech"
                    className="w-full px-3 py-2 text-sm bg-white border border-brand-border rounded-xl outline-none focus:border-brand-accent/40 transition-colors"
                  />
                </div>
                <div>
                  <label className="block type-label text-brand-muted mb-1.5">
                    Предложенная роль
                  </label>
                  <select
                    value={role}
                    onChange={(e) =>
                      setRole(e.target.value as "admin" | "head" | "manager")
                    }
                    className="w-full px-3 py-2 text-sm bg-white border border-brand-border rounded-xl outline-none focus:border-brand-accent/40 transition-colors"
                  >
                    {roleOptions.map((r) => (
                      <option key={r} value={r}>
                        {ROLE_LABEL[r]}
                      </option>
                    ))}
                  </select>
                  <p className="text-xs text-brand-muted mt-1 leading-tight">
                    После принятия приглашения пользователь сразу получит
                    выбранную роль. Позже её можно изменить в списке команды
                    {canGrantAdmin ? "." : " — это может сделать админ."}
                  </p>
                </div>
              </>
            )}
            {error && (
              <p className="text-sm text-rose">{error}</p>
            )}
          </div>

          <div className="px-6 py-4 border-t border-brand-border flex items-center justify-end gap-2">
            {sent ? (
              <Button onClick={handleClose}>Готово</Button>
            ) : (
              <>
                <Button variant="ghost" onClick={handleClose} disabled={busy}>
                  Отмена
                </Button>
                <Button onClick={handleSend} disabled={busy || !email.trim()}>
                  {busy && <Loader2 size={14} className="animate-spin" />}
                  {busy ? "Отправляем…" : "Отправить приглашение"}
                </Button>
              </>
            )}
          </div>
      </div>
    </Modal>
  );
}
