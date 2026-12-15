# Voice — ElevenLabs + browser speech, on every page

**Your existing ElevenLabs integration files were not included in the upload** (neither ZIP contains ElevenLabs code;
Checkpoint 04 used browser speech only). This build therefore adds a backend ElevenLabs proxy written against
ElevenLabs' public REST API. If your own integration uses different settings (voice ids, model, endpoint), set the
environment variables below or drop your module into `backend/app/integrations/elevenlabs.py` keeping the same two
functions (`tts`, `stt`).

**Status:** implemented; tested with a mocked ElevenLabs API and a scripted browser speech engine. Live ElevenLabs audio
**requires credentials** and was not verified here. Real microphone recognition was not testable in headless Chrome.

## How it works

| Step | Mechanism |
|---|---|
| Speech in (primary) | Browser `SpeechRecognition` with `en-IN` or `hi-IN`, live interim transcript in the chat |
| Speech in (fallback) | If the browser has no recognition but can record: 15-second recording → `POST /api/v1/voice/stt` → ElevenLabs speech-to-text (`scribe_v1`), only when the server has a key |
| Answer | The transcript is sent to the **same** `/copilot/chat` conversation (channel `voice`), so text and voice share one history |
| Speech out | `POST /api/v1/voice/tts` → ElevenLabs text-to-speech (`eleven_multilingual_v2`, mp3) → played in the browser. No key in the browser |
| Fallback out | Browser `speechSynthesis` with an `en-IN` / `hi-IN` voice when ElevenLabs is not configured or fails |

## Controls (Ask PULSE panel)

Mic (start/stop) · **interrupt** — tapping the mic or sending a new question stops speech immediately · Replay on every
answer · Stop · Voice on/off (mute) · "Read voice answers only / Read all answers" · Auto / EN / हिं language switch at
any point in the same conversation · New chat. Loading ("Checking your records…"), listening ("Listening…") and error
states are shown; microphone-blocked, no-speech, no-microphone and network errors have plain-language messages.

## Security

Authenticated endpoints only · plan feature `voice` (Growth and Pro; demo shops are on a Pro trial) · per-merchant
rate limit 30/min · text capped at `PULSE_VOICE_MAX_CHARS` (900) and counted against the plan's monthly
voice-character limit · audio uploads capped at 4 MB and limited to audio MIME types · provider errors never expose
the key (only the HTTP status is logged).

## Environment variable names

`ELEVENLABS_API_KEY` (or `XI_API_KEY`), `ELEVENLABS_VOICE_ID_EN`, `ELEVENLABS_VOICE_ID_HI` (or one `ELEVENLABS_VOICE_ID`),
`ELEVENLABS_MODEL_ID`, `ELEVENLABS_STT_MODEL_ID`, `ELEVENLABS_BASE_URL`, `ELEVENLABS_TIMEOUT_SECONDS`,
`PULSE_VOICE_MAX_CHARS`. If no voice id is set, ElevenLabs' public premade voice id in the code is used; set your own.

## Tests

Backend: browser fallback without a key (503 `TTS_NOT_CONFIGURED`), mocked ElevenLabs returns `audio/mpeg`, Hindi
voice id selection, text cap, key never in the response, unsupported upload type rejected, plan gating.
Frontend (Vitest): `en-IN`/`hi-IN` codes, browser fallback + interrupt, backend proxy used without any provider key in
the browser. Browser (Playwright, scripted speech engine): transcript → same chat → spoken reply in English and Hindi,
interruption, mute.
