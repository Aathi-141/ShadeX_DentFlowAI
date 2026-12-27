import { AlertTriangle } from "lucide-react";
import { PROCEDURE_LABELS_EN, type ProcedureCode } from "@/lib/types";

export type BadgeTone = "car" | "rct" | "scl" | "neutral";

const TONE_CLASSES: Record<BadgeTone, string> = {
  car: "bg-clinical-car-bg text-clinical-car-text border-clinical-car-border",
  rct: "bg-clinical-rct-bg text-clinical-rct-text border-clinical-rct-border",
  scl: "bg-clinical-scl-bg text-clinical-scl-text border-clinical-scl-border",
  neutral:
    "bg-clinical-neutral-bg text-clinical-neutral-text border-clinical-neutral-border",
};

const CODE_TO_TONE: Record<ProcedureCode, BadgeTone> = {
  CAR: "car",
  RCT: "rct",
  CRN: "rct",
  SCL: "scl",
  FIL: "neutral",
  EXT: "neutral",
};

interface StatusBadgeProps {
  /** Clinical procedure code (CAR, RCT, CRN, SCL, FIL, EXT) or custom label */
  code: ProcedureCode | string;
  /** Optional explicit tone override for non-procedure badges (e.g., warnings/statuses) */
  tone?: BadgeTone;
  /** When true, appends plain-language English label (e.g., "RCT — Root Canal Therapy") */
  showLabel?: boolean;
  className?: string;
}

export function StatusBadge({
  code,
  tone,
  showLabel = false,
  className = "",
}: StatusBadgeProps) {
  const upper = code.toUpperCase() as ProcedureCode;
  const resolvedTone: BadgeTone = tone ?? CODE_TO_TONE[upper] ?? "neutral";
  const plainLabel = showLabel ? PROCEDURE_LABELS_EN[upper] : undefined;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium leading-5 whitespace-nowrap ${TONE_CLASSES[resolvedTone]} ${className}`}
    >
      <span className="clinical-num font-semibold tracking-wide">{code}</span>
      {plainLabel ? (
        <span className="font-normal">— {plainLabel}</span>
      ) : null}
    </span>
  );
}

interface AllergyPillProps {
  note: string | null | undefined;
  className?: string;
}

export function AllergyPill({ note, className = "" }: AllergyPillProps) {
  if (!note || !note.trim()) return null;

  return (
    <span
      role="status"
      aria-label={`Allergy alert: ${note}`}
      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-semibold leading-5 whitespace-nowrap ${TONE_CLASSES.car} ${className}`}
    >
      <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>Allergy: {note}</span>
    </span>
  );
}
