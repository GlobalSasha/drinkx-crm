"use client";
import { useState, useCallback, useMemo } from "react";
import { X, Loader2 } from "lucide-react";
import { usePipelineStore } from "@/lib/store/pipeline-store";
import { usePoolFacets, usePoolLeads, useCreateSprint } from "@/lib/hooks/use-leads";
import {
  EMPTY_POOL_FILTERS,
  type PoolFilterState,
} from "@/lib/leads-pool-filters";
import { Toast } from "@/components/ui/Toast";
import { Modal } from "@/components/ui/Modal";
import { Button } from "@/components/ui/Button";
import { FilterChip } from "@/components/ui/FilterChip";

const SPRINT_CAPACITY = 20; // fallback if workspace value unavailable

const SEGMENTS = [
  "HoReCa",
  "Офисы",
  "Ритейл",
  "Производство",
  "Образование",
  "Медицина",
];

interface ToastState {
  id: number;
  message: string;
  type: "error" | "success";
}

interface Props {
  /** When provided, component is used standalone (not driven by pipeline store). */
  isOpen?: boolean;
  onClose?: () => void;
}

export function SprintModal({ isOpen: isOpenProp, onClose: onCloseProp }: Props = {}) {
  // Standalone mode: props override; pipeline mode: read from store.
  const { sprintModalOpen, closeSprintModal } = usePipelineStore();
  const isOpen = isOpenProp !== undefined ? isOpenProp : sprintModalOpen;
  const closeModal = onCloseProp ?? closeSprintModal;

  const [selectedCities, setSelectedCities] = useState<string[]>([]);
  const [selectedSegment, setSelectedSegment] = useState<string | null>(null);
  const [toasts, setToasts] = useState<ToastState[]>([]);

  const addToast = useCallback(
    (message: string, type: "error" | "success" = "success") => {
      const id = Date.now();
      setToasts((prev) => [...prev, { id, message, type }]);
      setTimeout(() => setToasts((prev) => prev.filter((t) => t.id !== id)), 4000);
    },
    []
  );

  // Выборка описывается тем же объектом, что и на «Базе лидов» (аудит G6).
  // Города и предварительный счёт берутся с сервера: раньше и то и другое
  // собиралось из загруженной страницы, поэтому «найдено N» означало
  // «N среди первых загруженных», а города, которых на той странице не
  // случилось, в список просто не попадали.
  const poolFilters: PoolFilterState = useMemo(
    () => ({
      ...EMPTY_POOL_FILTERS,
      segments: selectedSegment ? [selectedSegment] : [],
      cities: selectedCities,
    }),
    [selectedSegment, selectedCities],
  );

  // Одна строка: нужен только серверный счётчик, не сами карточки.
  const poolQuery = usePoolLeads(poolFilters, 1, { pageSize: 1 });
  const facetsQuery = usePoolFacets(poolFilters);

  const createSprint = useCreateSprint();

  const poolCities = (facetsQuery.data?.cities ?? []).map((c) => c.value);

  const previewFound = poolQuery.data?.total ?? 0;
  const previewAdded = Math.min(previewFound, SPRINT_CAPACITY);

  function toggleCity(city: string) {
    setSelectedCities((prev) =>
      prev.includes(city) ? prev.filter((c) => c !== city) : [...prev, city]
    );
  }

  function handleSubmit() {
    createSprint.mutate(
      {
        cities: selectedCities,
        segment: selectedSegment,
        limit: SPRINT_CAPACITY,
      },
      {
        onSuccess: (data) => {
          addToast(`Добавлено ${data.claimed_count} карточек в ваш спринт`, "success");
          setSelectedCities([]);
          setSelectedSegment(null);
          setTimeout(closeModal, 1500);
        },
        onError: () => {
          addToast("Ошибка при формировании спринта", "error");
        },
      }
    );
  }

  if (!isOpen) return null;

  return (
    <>
      <Modal open onClose={closeModal} title="Новый спринт">
        {/* Header */}
        <div className="flex items-center justify-between mb-5">
          <h3 className="text-lg font-semibold tracking-tight">
            Новый спринт
          </h3>
          <button
            onClick={closeModal}
            className="text-brand-muted hover:text-brand-primary transition-colors p-1 rounded-lg hover:bg-black/5"
          >
            <X size={18} />
          </button>
        </div>

        {/* Segment selector */}
        <div className="mb-5">
          <label className="font-mono text-xs uppercase tracking-[0.12em] text-brand-muted block mb-2">
            Сегмент
          </label>
          <div className="flex flex-wrap gap-1.5">
            <FilterChip
              active={selectedSegment === null}
              onClick={() => setSelectedSegment(null)}
            >
              Все
            </FilterChip>
            {SEGMENTS.map((s) => (
              <FilterChip
                key={s}
                active={selectedSegment === s}
                onClick={() =>
                  setSelectedSegment(selectedSegment === s ? null : s)
                }
              >
                {s}
              </FilterChip>
            ))}
          </div>
        </div>

        {/* City multi-select */}
        <div className="mb-5">
          <label className="font-mono text-xs uppercase tracking-[0.12em] text-brand-muted block mb-2">
            Города
            {(poolQuery.isLoading || facetsQuery.isLoading) && (
              <Loader2 size={10} className="inline-block ml-1 animate-spin" />
            )}
          </label>
          {poolCities.length === 0 && !facetsQuery.isLoading ? (
            <p className="text-xs text-brand-muted">Нет доступных городов в пуле</p>
          ) : (
            <div className="flex flex-wrap gap-1.5 max-h-60 overflow-y-auto">
              {poolCities.map((city) => (
                <FilterChip
                  key={city}
                  active={selectedCities.includes(city)}
                  onClick={() => toggleCity(city)}
                >
                  {city}
                </FilterChip>
              ))}
            </div>
          )}
        </div>

        {/* Preview */}
        <div className="bg-brand-bg rounded-xl px-4 py-3 mb-5">
          <p className="text-sm text-brand-muted">
            Найдено{" "}
            <span className="font-semibold text-brand-primary">{previewFound}</span>{" "}
            карточек → добавится{" "}
            <span className="font-semibold text-brand-accent">{previewAdded}</span>
          </p>
        </div>

        {/* Actions */}
        <div className="flex gap-2 justify-end">
          <Button variant="ghost" onClick={closeModal}>
            Отмена
          </Button>
          <Button
            onClick={handleSubmit}
            disabled={createSprint.isPending || previewAdded === 0}
          >
            {createSprint.isPending && (
              <Loader2 size={14} className="animate-spin" />
            )}
            Сформировать
          </Button>
        </div>
      </Modal>

      {/* Toasts */}
      <div className="fixed bottom-6 right-6 flex flex-col gap-2 z-[60] pointer-events-none">
        {toasts.map((t) => (
          <Toast key={t.id} message={t.message} type={t.type} />
        ))}
      </div>
    </>
  );
}
