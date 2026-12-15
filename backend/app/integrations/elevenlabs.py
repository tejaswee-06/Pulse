"""ElevenLabs text-to-speech and speech-to-text, called only from the backend.

The API key (ELEVENLABS_API_KEY) never reaches the browser. Text is length-capped before synthesis; audio uploads
for transcription are size-capped. Any provider failure returns None so the app falls back to the browser's own
speech engine instead of breaking the conversation.
"""
from __future__ import annotations

import logging

import requests

log = logging.getLogger("pulse.voice")
# ElevenLabs' public premade voice used only when no voice id is configured. Override with ELEVENLABS_VOICE_ID_EN/_HI.
DEFAULT_VOICE_ID = "21m00Tcm4TlvDq8ikWAM"
MAX_AUDIO_BYTES = 4 * 1024 * 1024


def configured(settings) -> bool:
    return bool(getattr(settings, "elevenlabs_api_key", ""))


def voice_for(settings, language: str) -> str:
    vid = settings.elevenlabs_voice_id_hi if language == "hi" else settings.elevenlabs_voice_id_en
    return vid or settings.elevenlabs_voice_id_en or settings.elevenlabs_voice_id_hi or DEFAULT_VOICE_ID


def tts(settings, text: str, language: str) -> bytes | None:
    if not configured(settings) or not text.strip():
        return None
    url = f"{settings.elevenlabs_base_url}/v1/text-to-speech/{voice_for(settings, language)}"
    body = {"text": text[: settings.voice_max_chars], "model_id": settings.elevenlabs_tts_model,
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}}
    try:
        r = requests.post(url, params={"output_format": "mp3_44100_128"}, json=body,
                          headers={"xi-api-key": settings.elevenlabs_api_key, "Accept": "audio/mpeg"},
                          timeout=settings.elevenlabs_timeout_seconds)
        if r.status_code >= 400 or not r.content:
            log.warning("elevenlabs tts failed with HTTP %s", r.status_code)
            return None
        return r.content
    except requests.RequestException:
        log.warning("elevenlabs tts request failed")
        return None


def stt(settings, audio: bytes, filename: str, content_type: str, language: str | None) -> dict | None:
    if not configured(settings) or not audio or len(audio) > MAX_AUDIO_BYTES:
        return None
    data = {"model_id": settings.elevenlabs_stt_model}
    if language in ("en", "hi"):
        data["language_code"] = {"en": "eng", "hi": "hin"}[language]
    try:
        r = requests.post(f"{settings.elevenlabs_base_url}/v1/speech-to-text", data=data,
                          files={"file": (filename or "speech.webm", audio, content_type or "audio/webm")},
                          headers={"xi-api-key": settings.elevenlabs_api_key}, timeout=settings.elevenlabs_timeout_seconds)
        if r.status_code >= 400:
            log.warning("elevenlabs stt failed with HTTP %s", r.status_code)
            return None
        j = r.json()
        text = (j.get("text") or "").strip()
        return {"text": text, "language_code": j.get("language_code")} if text else None
    except (requests.RequestException, ValueError):
        log.warning("elevenlabs stt request failed")
        return None
