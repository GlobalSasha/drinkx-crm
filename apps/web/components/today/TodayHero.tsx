"use client";

import type { ReactNode } from "react";
import Image from "next/image";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { C } from "@/lib/design-system";

export interface HeroAction {
  href: string;
  label: string;
}

interface Props {
  dateCaption: string;
  greeting: string;
  name: string;
  /** null — данные ещё грузятся. */
  summary: string | null;
  primary?: HeroAction | null;
  secondary?: HeroAction | null;
  /** Блок под сводкой — у руководителя инфографика по менеджерам. */
  children?: ReactNode;
}

/**
 * Приветствие на /today: Люси, героиня DrinkX, говорит «Доброе утро, Имя» и одну-две фразы
 * сводки из реальных цифр. Без анимаций — экран открывают десятки раз в день.
 * Блок `children` (карточки менеджеров) идёт ниже, на всю ширину, — высота
 * шапки с Люси от него не зависит.
 * На телефоне героиня скрыта: текст важнее, а картинка заняла бы полэкрана.
 */
export function TodayHero({ dateCaption, greeting, name, summary, primary, secondary, children }: Props) {
  return (
    <section className="relative overflow-hidden bg-white border border-brand-border rounded-card mb-6">
      <div className="grid sm:grid-cols-[200px_minmax(0,1fr)] lg:grid-cols-[240px_minmax(0,1fr)] sm:min-h-60">
        <div className="relative hidden sm:block overflow-hidden" aria-hidden>
          <div className="absolute left-1/2 bottom-0 w-48 h-48 -translate-x-1/2 translate-y-1/3 rounded-full bg-brand-soft" />
          <Image
            src="/today/lucy.webp"
            alt=""
            width={448}
            height={560}
            // Не priority: на телефоне блок скрыт, а priority грузит картинку всегда.
            loading="lazy"
            sizes="(min-width: 640px) 240px, 0px"
            className="absolute bottom-0 left-1/2 -translate-x-1/2 h-[96%] w-auto max-w-none"
          />
        </div>

        <div className="self-center p-6 sm:py-8 sm:pl-2 sm:pr-8">
          <p className="type-caption text-brand-muted">
            <span className="font-semibold text-brand-accent-text">Люси</span> · {dateCaption}
          </p>
          <h1 className={`type-page-title ${C.color.text} mt-2`}>
            {greeting}, <span className="text-brand-accent-text">{name}</span>
          </h1>

          {summary == null ? (
            <div className="mt-3 space-y-2" aria-hidden>
              <div className="h-4 w-full max-w-md rounded-full bg-brand-panel animate-pulse" />
              <div className="h-4 w-2/3 max-w-xs rounded-full bg-brand-panel animate-pulse" />
            </div>
          ) : (
            <p className="mt-3 max-w-prose type-body text-brand-muted-strong">{summary}</p>
          )}

          {(primary || secondary) && (
            <div className="mt-6 flex flex-wrap items-center gap-2">
              {primary && (
                <Button asChild className="coarse:h-11">
                  {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                  <Link href={primary.href as any}>
                    <span className="truncate max-w-72">{primary.label}</span>
                    <ArrowRight size={14} aria-hidden />
                  </Link>
                </Button>
              )}
              {secondary && (
                <Button asChild variant="ghost" className="coarse:h-11">
                  {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                  <Link href={secondary.href as any}>{secondary.label}</Link>
                </Button>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Блок под приветствием — на всю ширину, отдельной полосой: внутри
          колонки с текстом он растягивал шапку, и Люси вырастала поверх текста. */}
      {children && <div className="border-t border-brand-border px-6 pb-6 sm:px-8">{children}</div>}
    </section>
  );
}
