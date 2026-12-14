import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import type { AutomationOut } from "@/lib/types";

interface Props {
  automation: AutomationOut;
  onClose: () => void;
  onConfirm: () => void;
}

export function DeleteAutomationModal({ automation, onClose, onConfirm }: Props) {
  return (
    <Modal
      open
      onClose={onClose}
      title="Удалить автоматизацию?"
      dismissOnBackdrop={false}
    >
      <>
        <h3 className="text-base font-semibold mb-2">Удалить автоматизацию?</h3>
        <p className="text-sm text-brand-muted mb-5">
          Автоматизация{" "}
          <span className="font-semibold text-brand-primary">«{automation.name}»</span>{" "}
          будет удалена. Запущенные шаги текущих исполнений сохранятся в истории.
        </p>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Отмена
          </Button>
          <Button type="button" variant="destructive" onClick={onConfirm}>
            Удалить
          </Button>
        </div>
      </>
    </Modal>
  );
}
