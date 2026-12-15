"""Voice for the PULSE assistant on every page: ElevenLabs speech out, speech-to-text in, browser fallback.

Text and voice share ONE conversation: transcripts are sent to the same /copilot/chat endpoint, and the spoken
answer is the same message the text view shows. Authenticated, plan-gated, rate-limited, size-capped.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..growth import accounts
from ..integrations import elevenlabs
from ..services.auth import voice_limiter
from .deps import Principal, current_principal, get_ctx, get_db

router = APIRouter(prefix="/api/v1/voice", tags=["voice"])


@router.get("/config")
def voice_config(p: Principal = Depends(current_principal), db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    s = ctx.settings
    entitled = accounts.has_feature(db, p.merchant, "voice")
    db.commit()
    return {"entitled": entitled, "tts_provider": "ELEVENLABS" if elevenlabs.configured(s) else "BROWSER",
            "stt_provider": "BROWSER_SPEECH_RECOGNITION",
            "stt_fallback": "ELEVENLABS" if elevenlabs.configured(s) else None,
            "languages": [{"code": "en", "speech": "en-IN", "label": "English"},
                          {"code": "hi", "speech": "hi-IN", "label": "हिन्दी"}],
            "max_chars": s.voice_max_chars,
            "note": ("Voice replies use ElevenLabs." if elevenlabs.configured(s) else
                     "ElevenLabs is not configured on this server; the browser's own voice is used.")}


class TTSIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=3000)
    language: Literal["en", "hi", "hinglish"] = "en"


@router.post("/tts")
def tts(req: TTSIn, p: Principal = Depends(current_principal), db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    if not accounts.has_feature(db, p.merchant, "voice"):
        raise HTTPException(403, {"code": "PLAN_UPGRADE_REQUIRED", "feature": "voice", "required_plan": "GROWTH",
                                  "message": "Voice is part of the Growth plan."})
    if not elevenlabs.configured(ctx.settings):
        raise HTTPException(503, {"code": "TTS_NOT_CONFIGURED", "message": "Server voice is not configured; use the browser voice."})
    if not voice_limiter.allow(p.merchant.merchant_id):
        raise HTTPException(429, "Too many voice requests. Please wait a moment.")
    text = req.text[: ctx.settings.voice_max_chars]
    accounts.consume(db, p.merchant, "voice_characters", len(text))
    db.commit()
    audio = elevenlabs.tts(ctx.settings, text, "hi" if req.language == "hi" else "en")
    if audio is None:
        raise HTTPException(502, {"code": "TTS_FAILED", "message": "The voice service did not answer; use the browser voice."})
    return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


@router.post("/stt")
async def stt(file: UploadFile = File(...), language: str = Form("auto"), p: Principal = Depends(current_principal),
              db: Session = Depends(get_db), ctx=Depends(get_ctx)):
    if not accounts.has_feature(db, p.merchant, "voice"):
        raise HTTPException(403, {"code": "PLAN_UPGRADE_REQUIRED", "feature": "voice", "required_plan": "GROWTH",
                                  "message": "Voice is part of the Growth plan."})
    if not elevenlabs.configured(ctx.settings):
        raise HTTPException(503, {"code": "STT_NOT_CONFIGURED", "message": "Server speech-to-text is not configured."})
    if not voice_limiter.allow(p.merchant.merchant_id):
        raise HTTPException(429, "Too many voice requests. Please wait a moment.")
    ct = (file.content_type or "").split(";")[0]
    if ct not in ("audio/webm", "audio/ogg", "audio/mpeg", "audio/wav", "audio/x-wav", "audio/mp4", "audio/m4a"):
        raise HTTPException(415, "Unsupported audio type")
    audio = await file.read(elevenlabs.MAX_AUDIO_BYTES + 1)
    if len(audio) > elevenlabs.MAX_AUDIO_BYTES:
        raise HTTPException(413, "Recording is too long (max about 1 minute)")
    out = elevenlabs.stt(ctx.settings, audio, "speech", ct, language if language in ("en", "hi") else None)
    if out is None:
        raise HTTPException(502, {"code": "STT_FAILED", "message": "Could not understand the recording. Please try again or type."})
    return out
