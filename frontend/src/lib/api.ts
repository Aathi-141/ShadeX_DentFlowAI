import {
  API_BASE_URL,
  FeeScheduleItem,
  Patient,
  Quote,
  ToothFinding,
  VisitStage,
} from "./types";

export interface QuoteContext {
  patient: Patient;
  quote: Quote | null;
  findings: ToothFinding[];
  elapsed_seconds: number;
}

export interface QuoteItemPayload {
  id?: string;
  tooth_fdi: number;
  surface: string;
  condition: string;
  procedure_code: string;
  fee_lkr: number;
  visit_stage: VisitStage;
  confidence: number;
  confirmed: boolean;
}

export interface ApproveQuotePayload {
  patient_id: string;
  total_lkr: number;
  adjustment_lkr: number;
  installment_split: boolean;
  visit1_lkr: number;
  visit2_lkr: number;
  visit3_lkr: number;
  is_locked: boolean;
  elapsed_seconds?: number;
  items: QuoteItemPayload[];
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    cache: "no-store",
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // ignore JSON parse failure on error body
    }
    throw new Error(detail);
  }

  return res.json() as Promise<T>;
}

export function fetchFees(): Promise<FeeScheduleItem[]> {
  return requestJson<FeeScheduleItem[]>("/fees");
}

export function fetchQuoteContext(patientId: string): Promise<QuoteContext> {
  return requestJson<QuoteContext>(`/quotes/${encodeURIComponent(patientId)}`);
}

export function approveQuote(payload: ApproveQuotePayload): Promise<Quote> {
  return requestJson<Quote>("/quotes", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
