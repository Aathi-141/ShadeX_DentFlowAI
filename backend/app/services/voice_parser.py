"""Voice-to-FDI charting & Dental NLP engine (Module M2).

Pipeline:
1. Audio -> Text via Groq Whisper (whisper-large-v3-turbo) if audio uploaded & GROQ_API_KEY set.
2. Transcript -> Strict JSON via Google AI Studio Gemini Flash (8s timeout) if GEMINI_API_KEY set.
3. Automatic deterministic regex/keyword fallback if LLM key missing, times out, or returns invalid JSON.
4. Low-confidence guardrail: sets low_confidence=True if no findings mapped or any confidence < 0.75.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import httpx
from pydantic import ValidationError

from app.core.config import settings
from app.core.db import db
from app.core.schemas import VALID_FDI_TEETH, ToothFindingParsed, VoiceParseResponse

logger = logging.getLogger("dentflow.voice")

CONFIDENCE_THRESHOLD = 0.75
GEMINI_TIMEOUT_SECONDS = 8.0
GROQ_TIMEOUT_SECONDS = 25.0

GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "gemini-2.0-flash:generateContent"
)
GROQ_TRANSCRIPTION_ENDPOINT = "https://api.groq.com/openai/v1/audio/transcriptions"

SAMPLE_CLIPS_PATH = Path(__file__).resolve().parent / "sample_clips.json"

SYSTEM_PROMPT = """You are a dental charting extraction engine for Sri Lankan private dental clinics.
Convert the dentist's spoken clinical note into a STRICT JSON array of findings.
Return ONLY raw JSON (no markdown fences, no commentary).

Each array item MUST contain these exact keys:
- "tooth_fdi": integer in FDI notation (11-18, 21-28, 31-38, 41-48)
  Mapping guide:
  * "upper right 1..8" or "UR1..8" -> 11..18 (e.g., upper right 6 = 16)
  * "upper left 1..8"  or "UL1..8" -> 21..28 (e.g., upper left 1 = 21)
  * "lower left 1..8"  or "LL1..8" -> 31..38 (e.g., lower left 7 = 37)
  * "lower right 1..8" or "LR1..8" -> 41..48 (e.g., lower right 6 = 46)
- "surface": one of "distal", "mesial", "occlusal", "buccal", "lingual", "palatal", "incisal", "full"
- "condition": short clinical phrase (e.g., "deep caries", "mild calculus", "post-rct crown")
- "procedure_code": one of "CAR", "RCT", "CRN", "SCL", "FIL", "EXT", "CBU", "XRAY"
- "confidence": float between 0.0 and 1.0 (use < 0.75 whenever tooth number or procedure is ambiguous)

If no valid FDI tooth number can be identified, return an empty JSON array: [].
Never invent teeth that were not mentioned or strongly implied by quadrant + tooth number.
"""

# Word -> tooth position (1..8)
WORD_TO_POS: dict[str, int] = {
    "1": 1, "one": 1, "first": 1, "central": 1,
    "2": 2, "two": 2, "second": 2, "lateral": 2,
    "3": 3, "three": 3, "third": 3, "canine": 3,
    "4": 4, "four": 4, "fourth": 4,
    "5": 5, "five": 5, "fifth": 5,
    "6": 6, "six": 6, "sixth": 6,
    "7": 7, "seven": 7, "seventh": 7,
    "8": 8, "eight": 8, "eighth": 8, "wisdom": 8,
}

# Quadrant prefix mapping
QUADRANT_TO_BASE: dict[tuple[str, str], int] = {
    ("upper", "right"): 10,
    ("top", "right"): 10,
    ("maxillary", "right"): 10,
    ("upper", "left"): 20,
    ("top", "left"): 20,
    ("maxillary", "left"): 20,
    ("lower", "left"): 30,
    ("bottom", "left"): 30,
    ("mandibular", "left"): 30,
    ("lower", "right"): 40,
    ("bottom", "right"): 40,
    ("mandibular", "right"): 40,
}

SHORTHAND_QUADRANT_TO_BASE: dict[str, int] = {
    "ur": 10,
    "ul": 20,
    "ll": 30,
    "lr": 40,
}

SPOKEN_TOOTH_RE = re.compile(
    r"\b(?P<arch>upper|top|maxillary|lower|bottom|mandibular)\s+"
    r"(?P<side>right|left)\s+"
    r"(?P<pos>[1-8]|one|two|three|four|five|six|seven|eight|first|second|third|fourth|fifth|sixth|seventh|eighth|central|lateral|canine|wisdom)\b",
    re.IGNORECASE,
)

SHORTHAND_TOOTH_RE = re.compile(r"\b(?P<quad>ur|ul|ll|lr)\s*(?P<pos>[1-8])\b", re.IGNORECASE)

DIRECT_FDI_RE = re.compile(
    r"(?:tooth|#|fdi)?\s*\b(?P<fdi>1[1-8]|2[1-8]|3[1-8]|4[1-8])\b",
    re.IGNORECASE,
)

SURFACES = ("distal", "mesial", "occlusal", "buccal", "lingual", "palatal", "incisal")

# Ordered procedure rules: (code, regex, default_surface, default_condition, base_confidence)
PROCEDURE_RULES: list[tuple[str, re.Pattern[str], str, str, float]] = [
    ("RCT", re.compile(r"\b(rct|root\s*canal)\b", re.IGNORECASE), "distal", "deep caries", 0.91),
    ("CBU", re.compile(r"\b(core\s*build[\s-]*up|post[\s-]*rct\s*build)\b", re.IGNORECASE), "occlusal", "post-rct reinforcement", 0.87),
    ("CRN", re.compile(r"\b(zirconia|crown|cap|pfm)\b", re.IGNORECASE), "full", "post-rct crown", 0.89),
    ("SCL", re.compile(r"\b(scaling|scale|calculus|polish(?:ing)?|clean(?:ing)?|tartar)\b", re.IGNORECASE), "buccal", "mild calculus", 0.88),
    ("FIL", re.compile(r"\b(composite|filling|fill|restoration|gic)\b", re.IGNORECASE), "occlusal", "caries restoration", 0.86),
    ("EXT", re.compile(r"\b(extract(?:ion)?|remove|removal|pull)\b", re.IGNORECASE), "full", "non-restorable tooth", 0.88),
    ("XRAY", re.compile(r"\b(x[\s-]*ray|xray|radiograph|periapical)\b", re.IGNORECASE), "full", "diagnostic radiograph", 0.85),
    ("CAR", re.compile(r"\b(caries|decay|cavity|carious)\b", re.IGNORECASE), "occlusal", "dental caries", 0.80),
]


def load_sample_clips() -> list[dict[str, Any]]:
    """Return bundled static sample voice transcripts for zero-mic judge testing."""
    with SAMPLE_CLIPS_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _get_fee_map() -> dict[str, dict[str, Any]]:
    rows = db.list_rows("fee_schedule")
    return {str(r["code"]).upper(): r for r in rows}


def _enrich_finding(
    tooth_fdi: int,
    surface: str,
    condition: str,
    procedure_code: str,
    confidence: float,
    fee_map: dict[str, dict[str, Any]],
) -> ToothFindingParsed | None:
    if tooth_fdi not in VALID_FDI_TEETH:
        return None
    code = procedure_code.strip().upper()
    fee_row = fee_map.get(code)
    if not fee_row:
        fee_row = fee_map.get("CAR", {"code": "CAR", "default_fee_lkr": 3500, "default_visit_stage": 1})
        code = "CAR"
        confidence = min(confidence, 0.70)

    visit_stage = int(fee_row.get("default_visit_stage", 1))
    if visit_stage not in (1, 2, 3):
        visit_stage = 1

    try:
        return ToothFindingParsed(
            tooth_fdi=tooth_fdi,
            surface=(surface or "full").strip().lower(),
            condition=(condition or "clinical finding").strip(),
            procedure_code=code,
            fee_lkr=int(fee_row.get("default_fee_lkr", 0)),
            visit_stage=visit_stage,  # type: ignore[arg-type]
            confidence=round(max(0.0, min(1.0, float(confidence))), 2),
        )
    except ValidationError:
        return None


def _compute_low_confidence(findings: list[ToothFindingParsed]) -> bool:
    if not findings:
        return True
    return any(f.confidence < CONFIDENCE_THRESHOLD for f in findings)


def _extract_surface(clause: str, fallback: str) -> str:
    lower = clause.lower()
    for surf in SURFACES:
        if surf in lower:
            return surf
    return fallback


def _extract_condition(clause: str, fallback: str) -> str:
    lower = clause.lower()
    if "deep" in lower and ("caries" in lower or "decay" in lower):
        if "distal" in lower:
            return "deep distal caries"
        if "mesial" in lower:
            return "deep mesial caries"
        return "deep caries"
    if "mild" in lower and "calculus" in lower:
        return "mild calculus"
    if "caries" in lower or "decay" in lower or "cavity" in lower:
        return "caries"
    if "calculus" in lower or "tartar" in lower:
        return "calculus"
    return fallback


def _extract_teeth_from_clause(clause: str) -> list[int]:
    found: list[int] = []

    for match in SPOKEN_TOOTH_RE.finditer(clause):
        arch = match.group("arch").lower()
        side = match.group("side").lower()
        pos_word = match.group("pos").lower()
        base = QUADRANT_TO_BASE.get((arch, side))
        pos = WORD_TO_POS.get(pos_word)
        if base and pos:
            fdi = base + pos
            if fdi in VALID_FDI_TEETH and fdi not in found:
                found.append(fdi)

    for match in SHORTHAND_TOOTH_RE.finditer(clause):
        base = SHORTHAND_QUADRANT_TO_BASE.get(match.group("quad").lower())
        pos = int(match.group("pos"))
        if base:
            fdi = base + pos
            if fdi in VALID_FDI_TEETH and fdi not in found:
                found.append(fdi)

    # Ignore bare currency-like numbers by checking for "lkr" right before match
    for match in DIRECT_FDI_RE.finditer(clause):
        prefix = clause[max(0, match.start() - 6) : match.start()].lower()
        if "lkr" in prefix or "rs" in prefix:
            continue
        fdi = int(match.group("fdi"))
        if fdi in VALID_FDI_TEETH and fdi not in found:
            found.append(fdi)

    return found


def parse_with_regex(transcript: str) -> VoiceParseResponse:
    """Deterministic regex/keyword fallback parser (works 100% offline)."""
    fee_map = _get_fee_map()
    clauses = [c.strip() for c in re.split(r"[.;\n]+", transcript) if c.strip()]
    findings: list[ToothFindingParsed] = []
    seen_keys: set[tuple[int, str]] = set()

    for clause in clauses:
        teeth = _extract_teeth_from_clause(clause)
        if not teeth:
            continue

        matched_procedures: list[tuple[str, str, str, float]] = []
        for code, pattern, default_surface, default_condition, base_conf in PROCEDURE_RULES:
            if pattern.search(clause):
                matched_procedures.append((code, default_surface, default_condition, base_conf))

        # Avoid emitting standalone CAR when a definitive restorative/endo procedure is already paired
        definitive_codes = {"RCT", "FIL", "CRN", "EXT", "CBU"}
        has_definitive = any(code in definitive_codes for code, *_ in matched_procedures)
        if has_definitive:
            matched_procedures = [p for p in matched_procedures if p[0] != "CAR"]

        if not matched_procedures:
            # Tooth was mapped, but procedure was vague -> low-confidence guardrail triggers
            for tooth_fdi in teeth:
                item = _enrich_finding(
                    tooth_fdi=tooth_fdi,
                    surface=_extract_surface(clause, "full"),
                    condition="unspecified finding",
                    procedure_code="CAR",
                    confidence=0.60,
                    fee_map=fee_map,
                )
                if item and (item.tooth_fdi, item.procedure_code) not in seen_keys:
                    seen_keys.add((item.tooth_fdi, item.procedure_code))
                    findings.append(item)
            continue

        for tooth_fdi in teeth:
            for code, default_surface, default_condition, base_conf in matched_procedures:
                # Preserve crown's "full" surface instead of inheriting "distal" from caries in same sentence
                surface = "full" if code == "CRN" else _extract_surface(clause, default_surface)
                condition = (
                    "post-rct crown"
                    if code == "CRN"
                    else _extract_condition(clause, default_condition)
                )
                item = _enrich_finding(
                    tooth_fdi=tooth_fdi,
                    surface=surface,
                    condition=condition,
                    procedure_code=code,
                    confidence=base_conf,
                    fee_map=fee_map,
                )
                if item and (item.tooth_fdi, item.procedure_code) not in seen_keys:
                    seen_keys.add((item.tooth_fdi, item.procedure_code))
                    findings.append(item)

    low_conf = _compute_low_confidence(findings)
    message = (
        "Could not confidently map a tooth number or procedure. Please re-speak or tap a tooth manually."
        if low_conf
        else None
    )
    return VoiceParseResponse(
        engine="regex-fallback",
        low_confidence=low_conf,
        transcript=transcript.strip(),
        message=message,
        findings=findings,
    )


def _strip_json_fences(raw: str) -> str:
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _parse_with_gemini(transcript: str) -> VoiceParseResponse | None:
    """Call Google AI Studio Gemini Flash; return None on any error/timeout/invalid JSON."""
    if not settings.has_gemini:
        return None

    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": transcript}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }

    try:
        with httpx.Client(timeout=GEMINI_TIMEOUT_SECONDS) as client:
            res = client.post(
                GEMINI_ENDPOINT,
                params={"key": settings.GEMINI_API_KEY},
                json=payload,
            )
            res.raise_for_status()
            body = res.json()

        text = (
            body["candidates"][0]["content"]["parts"][0]["text"]
        )
        parsed = json.loads(_strip_json_fences(text))
        if not isinstance(parsed, list):
            logger.warning("Gemini response was not a JSON array — using regex fallback.")
            return None

        fee_map = _get_fee_map()
        findings: list[ToothFindingParsed] = []
        for entry in parsed:
            if not isinstance(entry, dict):
                continue
            item = _enrich_finding(
                tooth_fdi=int(entry.get("tooth_fdi", 0)),
                surface=str(entry.get("surface", "full")),
                condition=str(entry.get("condition", "clinical finding")),
                procedure_code=str(entry.get("procedure_code", "CAR")),
                confidence=float(entry.get("confidence", 0.5)),
                fee_map=fee_map,
            )
            if item:
                findings.append(item)

        low_conf = _compute_low_confidence(findings)
        message = (
            "Some findings have low confidence or no tooth could be mapped. Please re-speak or tap a tooth manually."
            if low_conf
            else None
        )
        return VoiceParseResponse(
            engine="gemini-flash",
            low_confidence=low_conf,
            transcript=transcript.strip(),
            message=message,
            findings=findings,
        )
    except Exception as exc:
        logger.warning("Gemini Flash parse failed (%s) — falling back to regex parser.", exc)
        return None


def transcribe_audio_with_groq(
    audio_bytes: bytes,
    filename: str = "dictation.webm",
    content_type: str = "audio/webm",
) -> tuple[str | None, str | None]:
    """Transcribe uploaded audio using Groq Whisper (whisper-large-v3-turbo).

    Returns (transcript_text, error_message).
    """
    if not settings.has_groq:
        return (
            None,
            "GROQ_API_KEY is not configured. Please use the Browser Web Speech API or enter/select a text transcript.",
        )
    if not audio_bytes:
        return None, "Uploaded audio file was empty."

    try:
        with httpx.Client(timeout=GROQ_TIMEOUT_SECONDS) as client:
            res = client.post(
                GROQ_TRANSCRIPTION_ENDPOINT,
                headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
                data={"model": "whisper-large-v3-turbo", "language": "en"},
                files={"file": (filename, audio_bytes, content_type or "audio/webm")},
            )
            res.raise_for_status()
            text = res.json().get("text", "").strip()
            if not text:
                return None, "Groq Whisper returned an empty transcript. Please re-speak clearly."
            return text, None
    except Exception as exc:
        logger.warning("Groq Whisper transcription failed: %s", exc)
        return (
            None,
            "Audio transcription failed temporarily. Please use Browser Web Speech API or paste a transcript.",
        )


def parse_clinical_transcript(transcript: str) -> VoiceParseResponse:
    """Try Gemini Flash first; seamlessly fall back to deterministic regex parser."""
    cleaned = transcript.strip()
    if not cleaned:
        return VoiceParseResponse(
            engine="regex-fallback",
            low_confidence=True,
            transcript="",
            message="Empty transcript received. Please speak or select a sample voice note.",
            findings=[],
        )

    llm_result = _parse_with_gemini(cleaned)
    if llm_result is not None:
        return llm_result

    return parse_with_regex(cleaned)
