-- DentFlow AI — Supabase PostgreSQL Schema (Module M1)
-- Safe to re-run in the Supabase SQL Editor.

CREATE TABLE IF NOT EXISTS patients (
    id TEXT PRIMARY KEY,
    full_name TEXT NOT NULL,
    phone TEXT NULL,
    preferred_lang TEXT NOT NULL DEFAULT 'en'
        CHECK (preferred_lang IN ('en', 'si', 'ta')),
    allergy_note TEXT NULL,
    status TEXT NOT NULL DEFAULT 'waiting'
        CHECK (status IN ('waiting', 'in_chair', 'completed')),
    chair_id TEXT NOT NULL DEFAULT 'Chair 01',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fee_schedule (
    code TEXT PRIMARY KEY,
    name_en TEXT NOT NULL,
    name_si TEXT NOT NULL,
    name_ta TEXT NOT NULL,
    default_fee_lkr INT NOT NULL CHECK (default_fee_lkr >= 0),
    default_visit_stage INT NOT NULL DEFAULT 1
        CHECK (default_visit_stage IN (1, 2, 3))
);

CREATE TABLE IF NOT EXISTS consultations (
    id TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    raw_transcript TEXT NOT NULL DEFAULT '',
    elapsed_seconds INT NOT NULL DEFAULT 0 CHECK (elapsed_seconds >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS tooth_findings (
    id TEXT PRIMARY KEY,
    consultation_id TEXT NOT NULL REFERENCES consultations(id) ON DELETE CASCADE,
    tooth_fdi INT NOT NULL,
    surface TEXT NOT NULL DEFAULT 'full',
    condition TEXT NOT NULL DEFAULT '',
    procedure_code TEXT NOT NULL REFERENCES fee_schedule(code),
    fee_lkr INT NOT NULL CHECK (fee_lkr >= 0),
    visit_stage INT NOT NULL DEFAULT 1
        CHECK (visit_stage IN (1, 2, 3)),
    confidence DOUBLE PRECISION NOT NULL DEFAULT 1.0
        CHECK (confidence >= 0.0 AND confidence <= 1.0),
    confirmed BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS quotes (
    id TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    total_lkr INT NOT NULL DEFAULT 0,
    adjustment_lkr INT NOT NULL DEFAULT 0,
    installment_split BOOLEAN NOT NULL DEFAULT TRUE,
    visit1_lkr INT NOT NULL DEFAULT 0,
    visit2_lkr INT NOT NULL DEFAULT 0,
    visit3_lkr INT NOT NULL DEFAULT 0,
    is_locked BOOLEAN NOT NULL DEFAULT FALSE,
    approved_at TIMESTAMPTZ NULL
);

CREATE TABLE IF NOT EXISTS follow_ups (
    id TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    quote_id TEXT NOT NULL REFERENCES quotes(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'advised'
        CHECK (status IN ('advised', 'scheduled', 'completed')),
    next_visit_label TEXT NOT NULL DEFAULT '',
    last_reminded_at TIMESTAMPTZ NULL
);

CREATE INDEX IF NOT EXISTS idx_consultations_patient_id ON consultations(patient_id);
CREATE INDEX IF NOT EXISTS idx_tooth_findings_consultation_id ON tooth_findings(consultation_id);
CREATE INDEX IF NOT EXISTS idx_quotes_patient_id ON quotes(patient_id);
CREATE INDEX IF NOT EXISTS idx_follow_ups_patient_id ON follow_ups(patient_id);
CREATE INDEX IF NOT EXISTS idx_follow_ups_status ON follow_ups(status);
