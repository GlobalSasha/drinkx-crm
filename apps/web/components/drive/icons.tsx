import type { DriveFileKind } from "@/lib/types";
import { KIND_LABEL } from "@/lib/drive-files";
import { cn } from "@/lib/cn";

/**
 * Значки файлов с Google Диска: лист с загнутым углом и метка формата.
 * Цвета Google (`#4285F4` и т. д.) живут только внутри этих значков — так
 * Google Таблицу видно отдельно от Excel ещё до чтения имени.
 */

const PAGE = "M8 1.5h12.5L30 11v20a3.5 3.5 0 0 1-3.5 3.5H8A3.5 3.5 0 0 1 4.5 31V5A3.5 3.5 0 0 1 8 1.5Z";
const FOLD = "M20 1.5v6.2a3.8 3.8 0 0 0 3.8 3.8H30Z";

function Sheet({ children }: { children: React.ReactNode }) {
  return (
    <>
      <path d={PAGE} fill="#fff" />
      <path d={PAGE} fill="currentColor" fillOpacity=".09" stroke="currentColor" strokeOpacity=".46" />
      <path d={FOLD} fill="currentColor" opacity=".48" />
      {children}
    </>
  );
}

/** Буква на плашке слева — у файлов Office. */
function Letter({ d }: { d: string }) {
  return (
    <>
      <rect x=".5" y="12.5" width="18" height="18" rx="3" fill="currentColor" />
      <path d={d} fill="#fff" />
    </>
  );
}

/** Метка целиком — у форматов, которые узнают по названию. */
function Label({ text }: { text: string }) {
  return (
    <>
      <rect x=".5" y="18" width="27" height="13" rx="2.5" fill="currentColor" />
      <text x="14" y="27.5" fontSize="8" fontWeight="800" textAnchor="middle" fill="#fff">
        {text}
      </text>
    </>
  );
}

function GoogleSheet({ color, children }: { color: string; children: React.ReactNode }) {
  return (
    <>
      <path d="M6 1h14l9 9v22q0 3-3 3H6q-3 0-3-3V4q0-3 3-3Z" fill={color} />
      <path d="m20 10 9 9v-9Z" fill="#111" opacity=".13" />
      <path d="M20 1v7q0 2 2 2h7Z" fill="#fff" opacity=".55" />
      {children}
    </>
  );
}

const ART: Record<DriveFileKind, { tone?: string; art: React.ReactNode }> = {
  word: {
    tone: "text-info",
    art: (
      <Sheet>
        <path d="M12 14h14v2H12zm0 4h14v2H12zm0 4h14v2H12zm0 4h12v2H12z" fill="currentColor" opacity=".68" />
        <Letter d="M2.8 16.9h2.5l1.5 6.7 1.6-6.7h2.3l1.6 6.7 1.5-6.7h2.4l-2.6 9.2H11l-1.5-6-1.6 6H5.4Z" />
      </Sheet>
    ),
  },
  excel: {
    tone: "text-success",
    art: (
      <Sheet>
        <path d="M12 14.5h14v13H12m0-4h14m-14-4h14M21.5 15v12" fill="none" stroke="currentColor" strokeWidth="1.3" opacity=".8" />
        <Letter d="M4.6 16.8h3l2 3.2 2-3.2h2.9l-3.4 4.6 3.5 4.9h-3l-2.1-3.5-2.2 3.5H4.4l3.6-4.9Z" />
      </Sheet>
    ),
  },
  excel_macro: { tone: "text-success", art: <Sheet><Label text="XLSM" /></Sheet> },
  powerpoint: {
    tone: "text-warning",
    art: (
      <Sheet>
        <path d="M20 14a7 7 0 1 0 7 7h-7z" fill="currentColor" opacity=".76" />
        <path d="M21.5 12.5v7h7a7 7 0 0 0-7-7Z" fill="currentColor" opacity=".46" />
        <Letter d="M6 16.5h4.2q4 0 4 3.4t-4 3.4H8.5v3.2H6zm2.5 2v2.9h1.7q1.6 0 1.6-1.5t-1.6-1.4Z" />
      </Sheet>
    ),
  },
  pdf: { tone: "text-rose", art: <Sheet><Label text="PDF" /></Sheet> },
  image: {
    tone: "text-info",
    art: (
      <Sheet>
        <circle cx="12" cy="14" r="2.5" fill="currentColor" />
        <path d="m7 29 7-9 4.5 5 3-3 5 7Z" fill="currentColor" opacity=".72" />
      </Sheet>
    ),
  },
  gdoc: {
    art: (
      <GoogleSheet color="#4285F4">
        <path d="M9 15h14v2H9zm0 4h14v2H9zm0 4h14v2H9zm0 4h9v2H9z" fill="#fff" />
      </GoogleSheet>
    ),
  },
  gsheet: {
    art: (
      <GoogleSheet color="#0F9D58">
        <path d="M9 16h14v12H9zm7 0v12m-7-8h14M9 24h14" fill="none" stroke="#fff" strokeWidth="1.6" />
      </GoogleSheet>
    ),
  },
  gslides: {
    art: (
      <GoogleSheet color="#F4B400">
        <path d="M8 15h16v12H8z" fill="none" stroke="#fff" strokeWidth="2.3" />
      </GoogleSheet>
    ),
  },
  other: { tone: "text-brand-muted", art: <Sheet><Label text="FILE" /></Sheet> },
};

export function FileTypeIcon({ kind, className }: { kind: DriveFileKind; className?: string }) {
  const { tone, art } = ART[kind] ?? ART.other;
  return (
    <svg
      viewBox="0 0 32 36"
      role="img"
      aria-label={KIND_LABEL[kind] ?? KIND_LABEL.other}
      className={cn("h-9 w-8 shrink-0", tone, className)}
    >
      {art}
    </svg>
  );
}

export function DriveFolderIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden className={cn("h-8 w-8 shrink-0", className)}>
      <path className="fill-brand-muted" d="M1 8q0-3 3-3h8l4 4h12q3 0 3 3v12q0 3-3 3H4q-3 0-3-3Z" />
      <path className="fill-brand-border" d="M1 13q0-2 2-2h26q2 0 2 2v11q0 3-3 3H4q-3 0-3-3Z" />
    </svg>
  );
}

export function DriveLogo({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 36 32" role="img" aria-label="Google Диск" className={cn("h-7 w-7 shrink-0", className)}>
      <path fill="#0066DA" d="M1 22l4 7a3 3 0 0 0 2.6 1.5L13 21H1.5Z" />
      <path fill="#00AC47" d="M1 22a3 3 0 0 1 0-3L10.3 3a3 3 0 0 1 2.6-1.5L18 10.4 11.9 21H1Z" />
      <path fill="#FFBA00" d="M23.1 1.5a3 3 0 0 1 2.6 1.5L35 19a3 3 0 0 1 0 3H24.7L13 1.5Z" />
      <path fill="#00832D" d="M10.8 2.4a3 3 0 0 1 2.1-.9H23L18 10.4 12.9 1.5Z" />
      <path fill="#2684FC" d="M6.7 30.4 12.1 21h12l5.3 9.2-.9.3H7.6Z" />
      <path fill="#EA4335" d="M24.1 21h11.3L31 29a3 3 0 0 1-2.6 1.5h-.1Z" />
    </svg>
  );
}
