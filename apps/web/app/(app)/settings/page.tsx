"use client";
// /settings — Sprint 2.3 G3.
//
// Left sidebar with sections, main content renders the active one.
// Only «Воронки» is live in v1; the rest are roadmap stubs (per the
// G3 spec: «Скоро» for Phase 2.4+). Read access is open to all roles;
// PipelinesSection internally gates write actions on useMe().role.
import { Suspense, useEffect, useState } from "react";
import { pageContainerVariants } from "@/components/ui/PageContainer";
import { PageHeader } from "@/components/ui/PageHeader";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  BellRing,
  Bot,
  ChevronDown,
  Coins,
  ChevronRight,
  KeyRound,
  Megaphone,
  Paintbrush,
  Package,
  Plug,
  ScrollText,
  Settings as SettingsIcon,
  Sparkles,
  Split,
  Trash2,
  UploadCloud,
  User,
  Users,
} from "lucide-react";
import clsx from "clsx";

import { AISection } from "@/components/settings/AISection";
import { AppearanceSection } from "@/components/settings/AppearanceSection";
import { BaseUpdateSection } from "@/components/settings/BaseUpdateSection";
import { CatalogSection } from "@/components/settings/CatalogSection";
import { ChannelsSection } from "@/components/settings/ChannelsSection";
import { CostsSection } from "@/components/settings/CostsSection";
import { CustomFieldsSection } from "@/components/settings/CustomFieldsSection";
import { LeadSourcesSection } from "@/components/settings/LeadSourcesSection";
import { LeadTrashSection } from "@/components/settings/LeadTrashSection";
import { PipelinesSection } from "@/components/settings/PipelinesSection";
import { TeamSection } from "@/components/settings/TeamSection";
import { TemplatesSection } from "@/components/settings/TemplatesSection";

type SectionKey =
  | "pipelines"
  | "team"
  | "channels"
  | "ai"
  | "costs"
  | "custom_fields"
  | "templates"
  | "lead_sources"
  | "catalog"
  | "appearance"
  | "base_update"
  | "trash"
  | "notifications"
  | "api";

interface SectionDef {
  key: SectionKey;
  label: string;
  icon: React.ReactNode;
  /** Live in v1 vs «Скоро» roadmap stub. */
  ready: boolean;
}

const SECTIONS: SectionDef[] = [
  { key: "pipelines",     label: "Воронки",      icon: <Split size={15} />,    ready: true  },
  { key: "team",          label: "Команда",      icon: <Users size={15} />,    ready: true  },
  { key: "channels",      label: "Каналы",       icon: <Plug size={15} />,     ready: true  },
  { key: "ai",            label: "AI",           icon: <Bot size={15} />,      ready: true  },
  { key: "costs",         label: "Расходы",      icon: <Coins size={15} />,    ready: true  },
  { key: "custom_fields", label: "Кастомные поля", icon: <Sparkles size={15} />, ready: true },
  { key: "templates",     label: "Шаблоны",      icon: <ScrollText size={15} />, ready: true },
  { key: "lead_sources",  label: "Источники лидов", icon: <Megaphone size={15} />, ready: true },
  { key: "catalog",       label: "Каталог КП",   icon: <Package size={15} />,  ready: true  },
  { key: "appearance",    label: "Внешний вид",  icon: <Paintbrush size={15} />, ready: true },
  { key: "base_update",   label: "Обновление базы", icon: <UploadCloud size={15} />, ready: true },
  { key: "trash",         label: "Корзина",      icon: <Trash2 size={15} />,   ready: true  },
  { key: "notifications", label: "Уведомления",  icon: <BellRing size={15} />, ready: false },
  { key: "api",           label: "API",          icon: <KeyRound size={15} />, ready: false },
];

export default function SettingsPage() {
  // useSearchParams must be inside a Suspense boundary per Next 15
  // App Router rules (build fails otherwise on prerender).
  return (
    <Suspense fallback={null}>
      <SettingsPageInner />
    </Suspense>
  );
}

function SettingsPageInner() {
  const params = useSearchParams();
  const initialSection = ((): SectionKey => {
    const raw = params?.get("section") ?? null;
    const liveKeys = SECTIONS.filter((s) => s.ready).map((s) => s.key);
    if (raw && (liveKeys as string[]).includes(raw)) {
      return raw as SectionKey;
    }
    return "pipelines";
  })();
  const [active, setActive] = useState<SectionKey>(initialSection);

  // Sync when ?section=… changes via Link navigation.
  useEffect(() => {
    const raw = params?.get("section") ?? null;
    const liveKeys = SECTIONS.filter((s) => s.ready).map((s) => s.key);
    if (raw && (liveKeys as string[]).includes(raw)) {
      setActive(raw as SectionKey);
    }
  }, [params]);

  return (
    <div className={pageContainerVariants({ surface: "reading" })}>
      <PageHeader icon={<SettingsIcon size={20} />} title="Настройки" />

      <div className="grid grid-cols-1 md:grid-cols-[200px_minmax(0,1fr)] gap-6">
        {/* Sidebar — Sprint 2.6 G3: «Скоро» entries fold into a
            <details> disclosure (collapsed by default) so the active
            sections sit alone at the top. Reduces the visual weight
            of three roadmap stubs (Профиль / Уведомления / API)
            without removing them from the IA. */}
        <nav className="flex md:flex-col gap-1 overflow-x-auto md:overflow-visible">
          {/* Profile is a separate route (/settings/profile), not an in-page
              section — render as a Link rather than a state-switch button. */}
          <Link
            // typedRoutes hasn't seen /settings/profile yet at tsc time.
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            href={"/settings/profile" as any}
            className="flex items-center gap-2 px-3 py-2 rounded-xl text-sm font-semibold whitespace-nowrap transition-colors text-brand-muted hover:bg-black/5 hover:text-brand-primary"
          >
            <User size={15} />
            <span className="flex-1 text-left">Мой профиль</span>
            <ChevronRight size={12} className="text-brand-muted" />
          </Link>

          {SECTIONS.filter((s) => s.ready).map((s) => {
            const isActive = active === s.key;
            return (
              <button
                key={s.key}
                type="button"
                onClick={() => setActive(s.key)}
                className={clsx(
                  "flex items-center gap-2 px-3 py-2 rounded-xl text-sm font-semibold whitespace-nowrap transition-colors",
                  isActive
                    ? "bg-brand-soft text-brand-accent"
                    : "text-brand-muted hover:bg-black/5 hover:text-brand-primary",
                )}
              >
                {s.icon}
                <span className="flex-1 text-left">{s.label}</span>
              </button>
            );
          })}

          {/* Roadmap stubs — collapsed by default. `<details>` is
              built-in so no third-party dep; we style the marker via
              the `[&::-webkit-details-marker]:hidden` pseudo (handled
              by the explicit ChevronDown rotation below). */}
          {SECTIONS.some((s) => !s.ready) && (
            <details className="group mt-1 md:mt-2 hidden md:block">
              <summary
                className="flex items-center gap-2 px-3 py-2 rounded-xl type-label text-brand-muted cursor-pointer list-none hover:bg-black/5 hover:text-brand-muted [&::-webkit-details-marker]:hidden"
              >
                <ChevronDown
                  size={12}
                  className="transition-transform duration-200 group-open:rotate-180"
                />
                <span className="flex-1 text-left">Скоро</span>
                <span className="type-label tabular-nums bg-black/5 rounded-full px-1.5 py-0.5">
                  {SECTIONS.filter((s) => !s.ready).length}
                </span>
              </summary>
              {SECTIONS.filter((s) => !s.ready).map((s) => (
                <div
                  key={s.key}
                  className="flex items-center gap-2 px-3 py-2 rounded-xl text-sm font-semibold whitespace-nowrap text-brand-muted cursor-not-allowed"
                  aria-disabled="true"
                >
                  {s.icon}
                  <span className="flex-1 text-left">{s.label}</span>
                </div>
              ))}
            </details>
          )}

          {/* Mobile: keep the original flat list with «скоро» chips —
              <details> wouldn't gracefully fit a horizontal scroller. */}
          <div className="contents md:hidden">
            {SECTIONS.filter((s) => !s.ready).map((s) => (
              <button
                key={`mobile-${s.key}`}
                type="button"
                disabled
                className="flex items-center gap-2 px-3 py-2 rounded-xl text-sm font-semibold whitespace-nowrap text-brand-muted cursor-not-allowed"
              >
                {s.icon}
                <span className="flex-1 text-left">{s.label}</span>
              </button>
            ))}
          </div>
        </nav>

        {/* Main — AppShell already provides the <main> landmark. */}
        <div className="min-w-0">
          {active === "pipelines" && <PipelinesSection />}
          {active === "team" && <TeamSection />}
          {active === "channels" && <ChannelsSection />}
          {active === "ai" && <AISection />}
          {active === "costs" && <CostsSection />}
          {active === "custom_fields" && <CustomFieldsSection />}
          {active === "templates" && <TemplatesSection />}
          {active === "lead_sources" && <LeadSourcesSection />}
          {active === "catalog" && <CatalogSection />}
          {active === "appearance" && <AppearanceSection />}
          {active === "base_update" && <BaseUpdateSection />}
          {active === "trash" && <LeadTrashSection />}
          {active !== "pipelines" &&
            active !== "team" &&
            active !== "channels" &&
            active !== "ai" &&
            active !== "costs" &&
            active !== "custom_fields" &&
            active !== "templates" &&
            active !== "lead_sources" &&
            active !== "catalog" &&
            active !== "appearance" &&
            active !== "base_update" &&
            active !== "trash" && (
              <div className="bg-brand-bg/60 border border-brand-border rounded-card px-6 py-12 text-center">
                <p className="text-sm text-brand-muted">Эта секция появится позже.</p>
              </div>
            )}
        </div>
      </div>
    </div>
  );
}
