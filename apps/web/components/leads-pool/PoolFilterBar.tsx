"use client";

import { useId, useState } from "react";
import { ChevronDown, SlidersHorizontal, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { FilterChip } from "@/components/ui/FilterChip";
import { SearchInput } from "@/components/ui/SearchInput";
import { MultiSelectDropdown } from "@/components/ui/MultiSelectDropdown";
import { FitSlider } from "@/components/leads-pool/FitSlider";
import { DEAL_BRANDS, type WebFormOut } from "@/lib/types";

const TIER_OPTIONS = ["A", "B", "C", "D"];
const PRIORITY_OPTIONS = ["A", "B", "C", "D"];

interface Props {
  search: string;
  setSearch: (v: string) => void;
  segments: string[];
  segmentFilters: string[];
  setSegmentFilters: (v: string[]) => void;
  segmentCounts: Record<string, number>;
  countries: string[];
  countryFilters: string[];
  setCountryFilters: (v: string[]) => void;
  countryCounts: Record<string, number>;
  cities: string[];
  cityFilters: string[];
  setCityFilters: (v: string[]) => void;
  cityCounts: Record<string, number>;
  priorityFilters: string[];
  setPriorityFilters: (v: string[]) => void;
  priorityCounts: Record<string, number>;
  tierFilters: string[];
  setTierFilters: (v: string[]) => void;
  tierCounts: Record<string, number>;
  dealTypes: string[];
  dealTypeFilters: string[];
  setDealTypeFilters: (v: string[]) => void;
  dealTypeCounts: Record<string, number>;
  dealBrandFilters: string[];
  setDealBrandFilters: (v: string[]) => void;
  dealBrandCounts: Record<string, number>;
  sources: string[];
  sourceFilters: string[];
  setSourceFilters: (v: string[]) => void;
  sourceCounts: Record<string, number>;
  forms: WebFormOut[];
  formId: string | undefined;
  setFormId: (v: string | undefined) => void;
  needsReview: boolean | undefined;
  setNeedsReview: (v: boolean | undefined | ((prev: boolean | undefined) => boolean | undefined)) => void;
  tags: string[];
  tagFilters: string[];
  setTagFilters: (v: string[]) => void;
  tagCounts: Record<string, number>;
  fitMin: number;
  setFitMin: (v: number) => void;
  hasEmailOnly: boolean;
  setHasEmailOnly: (v: boolean | ((prev: boolean) => boolean)) => void;
  hasPhoneOnly: boolean;
  setHasPhoneOnly: (v: boolean | ((prev: boolean) => boolean)) => void;
  activeFilterCount: number;
  selectedFilterCount: number;
  resetAllFilters: () => void;
}

// ---- Two filter rows: search/categories, then additional conditions.
// Order: text search → categorical dropdowns → numeric/boolean
// modifiers → reset. Categorical filters that have nothing to
// offer (e.g. zero unique sources in the dataset) hide their
// dropdown to keep the bar from getting noisy. ----

export function PoolFilterBar({
  search,
  setSearch,
  segments,
  segmentFilters,
  setSegmentFilters,
  segmentCounts,
  countries,
  countryFilters,
  setCountryFilters,
  countryCounts,
  cities,
  cityFilters,
  setCityFilters,
  cityCounts,
  priorityFilters,
  setPriorityFilters,
  priorityCounts,
  tierFilters,
  setTierFilters,
  tierCounts,
  dealTypes,
  dealTypeFilters,
  setDealTypeFilters,
  dealTypeCounts,
  dealBrandFilters,
  setDealBrandFilters,
  dealBrandCounts,
  sources,
  sourceFilters,
  setSourceFilters,
  sourceCounts,
  forms,
  formId,
  setFormId,
  needsReview,
  setNeedsReview,
  tags,
  tagFilters,
  setTagFilters,
  tagCounts,
  fitMin,
  setFitMin,
  hasEmailOnly,
  setHasEmailOnly,
  hasPhoneOnly,
  setHasPhoneOnly,
  activeFilterCount,
  selectedFilterCount,
  resetAllFilters,
}: Props) {
  const [filtersOpen, setFiltersOpen] = useState(false);
  const filtersId = useId();

  return (
    <div className="mt-4 flex flex-wrap items-center gap-x-2 gap-y-3">
      {/* Search — name + email + phone + INN. */}
      <div className="min-w-0 flex-1 lg:w-80 lg:flex-none">
        <SearchInput
          size="sm"
          type="text"
          aria-label="Поиск по базе лидов"
          placeholder="Поиск: имя, email, телефон, ИНН"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      <Button
        type="button"
        variant="ghost"
        size="sm"
        aria-label={`Фильтры (${selectedFilterCount})`}
        aria-expanded={filtersOpen}
        aria-controls={filtersId}
        onClick={() => setFiltersOpen((open) => !open)}
        className="shrink-0 text-brand-primary lg:hidden"
      >
        <SlidersHorizontal size={14} aria-hidden="true" />
        Фильтры
        <span className={`rounded-full px-2 type-caption tabular-nums ${selectedFilterCount > 0 ? "bg-brand-soft text-brand-accent-text" : "text-brand-muted"}`}>
          {selectedFilterCount}
        </span>
        <ChevronDown size={14} aria-hidden="true" className={filtersOpen ? "rotate-180" : ""} />
      </Button>
      {/* Keep controls mounted so collapsing preserves selections and focus state. */}
      <div id={filtersId} className={`w-full space-y-3 lg:contents lg:space-y-0 ${filtersOpen ? "" : "hidden"}`}>
        <div className="flex flex-wrap items-center gap-2 lg:contents">
          <MultiSelectDropdown
            triggerClassName="h-8"
            label="Сегмент"
            options={segments}
            selected={segmentFilters}
            onChange={setSegmentFilters}
            counts={segmentCounts}
          />

          <MultiSelectDropdown
            triggerClassName="h-8"
            label="Страна"
            options={countries}
            selected={countryFilters}
            onChange={setCountryFilters}
            counts={countryCounts}
          />

          <MultiSelectDropdown
            triggerClassName="h-8"
            label="Город"
            options={cities}
            selected={cityFilters}
            onChange={setCityFilters}
            counts={cityCounts}
          />

          <MultiSelectDropdown
            triggerClassName="h-8"
            label="Приоритет"
            options={PRIORITY_OPTIONS}
            selected={priorityFilters}
            onChange={setPriorityFilters}
            counts={priorityCounts}
          />

          <MultiSelectDropdown
            triggerClassName="h-8"
            label="Tier"
            options={TIER_OPTIONS}
            selected={tierFilters}
            onChange={setTierFilters}
            counts={tierCounts}
          />

          {dealTypes.length > 0 && (
            <MultiSelectDropdown
              triggerClassName="h-8"
              label="Тип сделки"
              options={dealTypes}
              selected={dealTypeFilters}
              onChange={setDealTypeFilters}
              counts={dealTypeCounts}
            />
          )}

          <MultiSelectDropdown
            triggerClassName="h-8"
            label="Бренд"
            options={[...DEAL_BRANDS]}
            selected={dealBrandFilters}
            onChange={setDealBrandFilters}
            counts={dealBrandCounts}
          />

          {sources.length > 0 && (
            <MultiSelectDropdown
              triggerClassName="h-8"
              label="Источник"
              options={sources}
              selected={sourceFilters}
              onChange={setSourceFilters}
              counts={sourceCounts}
            />
          )}

          <select
            aria-label="Форма заявки"
            value={formId ?? ""}
            onChange={(e) => setFormId(e.target.value || undefined)}
            className="h-8 max-w-full sm:max-w-64 type-button px-3 rounded-full bg-white border border-brand-border outline-none focus:border-brand-accent"
          >
            <option value="">Все источники</option>
            {forms
              .filter((f) => f.is_active)
              .map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name}
                </option>
              ))}
          </select>

        </div>
        <div className="flex w-full flex-wrap items-center gap-2">
          <FilterChip
            active={needsReview === true}
            onClick={() => setNeedsReview((v) => (v === true ? undefined : true))}
            className="whitespace-nowrap"
          >
            Только AI-созданные
          </FilterChip>

          {tags.length > 0 && (
            <MultiSelectDropdown
              triggerClassName="h-8"
              label="Теги"
              options={tags}
              selected={tagFilters}
              onChange={setTagFilters}
              counts={tagCounts}
            />
          )}

          <span aria-hidden="true" className="hidden h-6 border-l border-brand-border sm:block" />

          <FitSlider value={fitMin} onChange={setFitMin} />

          <span aria-hidden="true" className="hidden h-6 border-l border-brand-border sm:block" />

          {/* Keep the two contact conditions together when rows wrap. */}
          <div className="flex items-center gap-2">
            <FilterChip active={hasEmailOnly} onClick={() => setHasEmailOnly((v) => !v)}>
              С email
            </FilterChip>
            <FilterChip active={hasPhoneOnly} onClick={() => setHasPhoneOnly((v) => !v)}>
              С телефоном
            </FilterChip>
          </div>

          {activeFilterCount > 0 && (
            <>
              <span aria-hidden="true" className="hidden h-6 border-l border-brand-border sm:block" />
              <Button
                type="button"
                variant="destructive"
                size="sm"
                onClick={resetAllFilters}
              >
                <X size={12} />
                Сбросить ({activeFilterCount})
              </Button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
