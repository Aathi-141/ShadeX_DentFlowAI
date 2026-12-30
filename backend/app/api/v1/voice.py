from fastapi import APIRouter, HTTPException, Request, status

from app.core.schemas import SampleVoiceClip, VoiceParseRequest, VoiceParseResponse
from app.services.voice_parser import (
    load_sample_clips,
    parse_clinical_transcript,
    transcribe_audio_with_groq,
)

router = APIRouter(prefix="/voice", tags=["Voice & Dental NLP"])


@router.get("/samples", response_model=list[SampleVoiceClip])
def get_sample_clips():
    """Return 3 preloaded clinical voice transcripts for 1-click mic-free judge testing."""
    return load_sample_clips()


@router.post("/parse", response_model=VoiceParseResponse)
async def parse_voice(request: Request):
    """Parse spoken clinical observations into validated FDI tooth findings.

    Accepts either:
    - application/json: {"patient_id": "p_001", "transcript": "..."}
    - multipart/form-data: optional "audio" file (Groq Whisper) and/or "transcript" text field
    """
    content_type = request.headers.get("content-type", "").lower()

    if "multipart/form-data" in content_type:
        form = await request.form()
        raw_transcript = str(form.get("transcript") or "").strip()
        audio_field = form.get("audio")

        if audio_field is not None and hasattr(audio_field, "read"):
            audio_bytes = await audio_field.read()
            filename = getattr(audio_field, "filename", None) or "dictation.webm"
            audio_mime = getattr(audio_field, "content_type", None) or "audio/webm"
            transcribed, err = transcribe_audio_with_groq(audio_bytes, filename, audio_mime)
            if err:
                if raw_transcript:
                    result = parse_clinical_transcript(raw_transcript)
                    result.message = err
                    return result
                return VoiceParseResponse(
                    engine="regex-fallback",
                    low_confidence=True,
                    transcript="",
                    message=err,
                    findings=[],
                )
            raw_transcript = transcribed or ""

        if not raw_transcript:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide either a non-empty 'transcript' text field or an 'audio' file upload.",
            )
        return parse_clinical_transcript(raw_transcript)

    # Default: application/json
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON body. Expected {'patient_id': '...', 'transcript': '...'}.",
        ) from exc

    try:
        payload = VoiceParseRequest.model_validate(body)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return parse_clinical_transcript(payload.transcript)
