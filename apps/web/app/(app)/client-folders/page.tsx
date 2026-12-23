"use client";
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { FolderOpen } from "lucide-react";
import type { DriveLeadBrief, DriveMatches } from "@/lib/types";
import { C } from "@/lib/design-system";
import { driveError, filesCount } from "@/lib/drive-files";
import { useMe } from "@/lib/hooks/use-me";
import { useDriveMatches, useLinkDriveFolder } from "@/lib/hooks/use-lead-drive";
import { FolderLink } from "@/components/drive/FolderLink";
import { Button } from "@/components/ui/Button";
import { FilterChip } from "@/components/ui/FilterChip";
import { LoadingState } from "@/components/ui/LoadingState";
import { PageContainer } from "@/components/ui/PageContainer";
import { PageHeader } from "@/components/ui/PageHeader";
import { SearchInput } from "@/components/ui/SearchInput";

type Match = DriveMatches["items"][number];
type View = "similar" | "linked" | "none";

const VIEWS: { key: View; label: string; test: (m: Match) => boolean }[] = [
  { key: "similar", label: "Есть похожий лид", test: (m) => m.candidates.length > 0 },
  { key: "linked", label: "Привязаны", test: (m) => m.linked.length > 0 },
  { key: "none", label: "Лид не найден", test: (m) => !m.linked.length && !m.candidates.length },
];

/** Папки клиентов с Google Диска и лиды, к которым они подходят. */
export default function ClientFoldersPage() {
  const router = useRouter();
  const { data: me } = useMe();
  const allowed = me?.role === "admin" || me?.role === "head";
  useEffect(() => {
    if (me && !allowed) router.replace("/today");
  }, [me, allowed, router]);

  const matches = useDriveMatches(allowed);
  const [view, setView] = useState<View>("similar");
  const [text, setText] = useState("");

  const items = useMemo(() => matches.data?.items ?? [], [matches.data]);
  const shown = useMemo(() => {
    const test = VIEWS.find((v) => v.key === view)!.test;
    const q = text.trim().toLocaleLowerCase("ru");
    return items.filter(
      (m) =>
        test(m) &&
        (!q ||
          [m.folder.name, ...m.linked.map((l) => l.company_name), ...m.candidates.map((l) => l.company_name)]
            .some((name) => name.toLocaleLowerCase("ru").includes(q))),
    );
  }, [items, view, text]);

  if (!allowed) return null;

  return (
    <PageContainer>
      <PageHeader
        icon={<FolderOpen size={20} />}
        title="Папки клиентов"
        subtitle="Привяжите папки с Google Диска к лидам — файлы появятся в карточках. На Диске ничего не меняется."
      />
      {matches.isPending ? (
        <LoadingState label="Сравниваем папки и лидов…" />
      ) : matches.isError ? (
        <Notice text="Не удалось загрузить папки.">
          <Button variant="pill" onClick={() => matches.refetch()}>Повторить</Button>
        </Notice>
      ) : !matches.data.enabled ? (
        <Notice text="Google Диск к CRM не подключён." />
      ) : !matches.data.ready ? (
        <Notice text="CRM впервые читает Google Диск. Это займёт несколько минут.">
          <Button variant="pill" onClick={() => matches.refetch()}>Проверить снова</Button>
        </Notice>
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            {VIEWS.map((v) => (
              <FilterChip
                key={v.key}
                active={view === v.key}
                onClick={() => setView(v.key)}
                className="coarse:h-11"
              >
                {v.label}
                <span className="tabular-nums">{items.filter(v.test).length}</span>
              </FilterChip>
            ))}
            <div className="w-full sm:ml-auto sm:w-64">
              <SearchInput
                size="sm"
                className="coarse:h-11"
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Папка или компания"
                aria-label="Папка или компания"
              />
            </div>
          </div>
          {view === "none" && shown.length > 0 && (
            <p className="type-body mb-4 text-brand-muted">
              Если лид называется иначе, откройте его карточку → «Документы» → «Выбрать папку».
            </p>
          )}
          {shown.length === 0 ? (
            <Notice text={text.trim() ? "Ничего не нашли." : "Здесь пусто."} />
          ) : (
            <ul className="space-y-3">
              {shown.map((m) => <FolderRow key={m.folder.id} match={m} />)}
            </ul>
          )}
        </>
      )}
    </PageContainer>
  );
}

function Notice({ text, children }: { text: string; children?: React.ReactNode }) {
  return (
    <div role="status" className="rounded-card border border-brand-border bg-white p-6">
      <p className="type-body text-brand-muted">{text}</p>
      {children && <div className="mt-3">{children}</div>}
    </div>
  );
}

function FolderRow({ match }: { match: Match }) {
  const link = useLinkDriveFolder();
  return (
    <li className="grid gap-4 rounded-card border border-brand-border bg-white p-4 sm:p-6 lg:grid-cols-2">
      <FolderLink folder={match.folder} meta={filesCount(match.folder.files_total)} />
      <div className="min-w-0 space-y-3">
        {match.linked.map((lead) => (
          <LeadLine key={lead.id} lead={lead}>
            <span className="type-label text-success">Привязана</span>
          </LeadLine>
        ))}
        {match.candidates.map((lead) => (
          <LeadLine key={lead.id} lead={lead}>
            <Button
              variant="pill"
              size="sm"
              className="coarse:h-11"
              disabled={link.isPending}
              aria-label={`Привязать папку «${match.folder.name}» к лиду «${lead.company_name}»`}
              onClick={() => link.mutate({ leadId: lead.id, folderId: match.folder.id })}
            >
              Привязать
            </Button>
          </LeadLine>
        ))}
        {link.isError && (
          <p role="alert" className="type-caption text-rose">{driveError(link.error)}</p>
        )}
      </div>
    </li>
  );
}

function LeadLine({ lead, children }: { lead: DriveLeadBrief; children: React.ReactNode }) {
  const meta = [lead.city, lead.stage_name, lead.owner_name ?? "Без ответственного"];
  return (
    <div className="flex items-center justify-between gap-3">
      <div className="min-w-0">
        <Link
          href={`/leads/${lead.id}?tab=documents`}
          className={`type-body rounded-md font-medium text-brand-primary [overflow-wrap:anywhere] transition-colors hover:text-brand-accent-text ${C.focusRing}`}
        >
          {lead.company_name}
        </Link>
        <p className="type-caption mt-1 text-brand-muted">{meta.filter(Boolean).join(" · ")}</p>
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}
