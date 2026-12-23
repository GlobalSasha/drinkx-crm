"use client";
import { useState } from "react";
import { X, ArrowRight, AlertTriangle } from "lucide-react";
import { useTransferLead } from "@/lib/hooks/use-leads";
import { useUsers } from "@/lib/hooks/use-users";
import { activeUsers } from "@/lib/active-users";
import { useMe } from "@/lib/hooks/use-me";
import { apiErrorDetail } from "@/lib/api-error";
import { Modal } from "@/components/ui/Modal";
import { UserSelect } from "@/components/ui/UserSelect";

interface Props {
  leadId: string;
  currentAssignedTo: string | null;
  onClose: () => void;
  onSuccess: () => void;
}

/**
 * Передача лида другому менеджеру.
 *
 * Получатель выбирается из списка пользователей рабочего пространства
 * (`GET /api/users`, открыт для всех ролей) через общий `UserSelect`.
 * Бэкенд по-прежнему проверяет, что получатель состоит в том же
 * рабочем пространстве, и возвращает 400, если это не так — ошибка
 * показывается прямо в модалке.
 */
export function TransferModal({ leadId, currentAssignedTo, onClose, onSuccess }: Props) {
  const transfer = useTransferLead();
  const usersQuery = useUsers();
  const meQuery = useMe();

  const [toUserId, setToUserId] = useState<string | null>(null);
  const [comment, setComment] = useState("");
  const [keepAsParticipant, setKeepAsParticipant] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const users = activeUsers(usersQuery.data?.items);
  const options = users.filter((u) => u.id !== currentAssignedTo);

  const canSubmit = !!toUserId && !transfer.isPending;

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!canSubmit) {
      if (!toUserId) setError("Выберите, кому передать лид");
      return;
    }

    transfer.mutate(
      {
        leadId,
        to_user_id: toUserId,
        comment: comment.trim() || null,
        keep_as_participant: keepAsParticipant,
      },
      {
        onSuccess: () => {
          onSuccess();
          onClose();
        },
        onError: (err) => {
          setError(apiErrorDetail(err, "Не удалось передать лид"));
        },
      },
    );
  }

  return (
    <Modal open onClose={onClose} title="Передать лид">
      <form onSubmit={handleSubmit} className="-m-6 p-6 max-h-[90vh] overflow-y-auto">
          {/* Header */}
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="text-base font-semibold tracking-tight text-brand-primary">
                Передать лид
              </h2>
              <p className="text-xs text-brand-muted mt-0.5">
                Новый владелец увидит лид в своём списке и получит уведомление.
                Лид вернётся на «Первый контакт» (кроме «Не отвечает», закрытых и
                лидов с незавершённым проектом),
                просроченные задачи уйдут в архив, остальные перейдут новому
                владельцу вместе с задачей «Освежить контакт».
              </p>
            </div>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg hover:bg-black/5 text-brand-muted transition-colors shrink-0"
              aria-label="Закрыть"
            >
              <X size={18} />
            </button>
          </div>

          {/* Recipient */}
          <div className="mb-3">
            <label
              htmlFor="transfer-to-user"
              className="block font-mono text-xs uppercase tracking-[0.12em] text-brand-muted mb-1.5"
            >
              Кому передать
            </label>
            {usersQuery.isLoading ? (
              <p className="text-xs text-brand-muted">Загружаем список…</p>
            ) : options.length === 0 ? (
              <p className="text-xs text-brand-muted">
                В рабочем пространстве нет других пользователей.
              </p>
            ) : (
              <UserSelect
                id="transfer-to-user"
                value={toUserId}
                onChange={setToUserId}
                users={options}
                meId={meQuery.data?.id}
                allowEmpty
                emptyLabel="Выберите пользователя"
                className="w-full"
              />
            )}
          </div>

          {/* Optional comment */}
          <div className="mb-4">
            <label
              htmlFor="transfer-comment"
              className="block font-mono text-xs uppercase tracking-[0.12em] text-brand-muted mb-1.5"
            >
              Комментарий <span className="text-brand-muted">(необязательно)</span>
            </label>
            <textarea
              id="transfer-comment"
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder="Например: «Уехал в отпуск, передаю на твою территорию»"
              rows={2}
              maxLength={500}
              className="w-full px-3 py-2 text-sm bg-brand-bg border border-brand-border rounded-xl outline-none focus:border-brand-accent/40 focus:bg-white resize-none transition"
            />
          </div>

          <label className="mb-4 flex items-start gap-2 text-sm text-brand-primary cursor-pointer">
            <input
              type="checkbox"
              checked={keepAsParticipant}
              onChange={(e) => setKeepAsParticipant(e.target.checked)}
              className="mt-0.5 shrink-0"
            />
            <span>Остаться участником — продолжать видеть карточку</span>
          </label>

          {/* Error */}
          {error && (
            <div className="mb-3 flex items-start gap-2 bg-rose/5 border border-rose/20 rounded-xl px-3 py-2">
              <AlertTriangle size={14} className="text-rose shrink-0 mt-0.5" />
              <p className="text-xs text-rose">{error}</p>
            </div>
          )}

          {/* Actions */}
          <div className="flex gap-2 justify-end">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-full text-sm font-semibold text-brand-muted bg-brand-bg hover:bg-brand-panel transition"
            >
              Отмена
            </button>
            <button
              type="submit"
              disabled={!canSubmit}
              className="inline-flex items-center gap-1.5 px-5 py-2 rounded-full text-sm font-semibold bg-brand-accent text-white transition hover:bg-brand-accent/90 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {transfer.isPending ? "..." : (
                <>
                  Передать
                  <ArrowRight size={13} />
                </>
              )}
            </button>
          </div>
        </form>
    </Modal>
  );
}
