import { requestAudio, uploadAudio } from '../api'

/**
 * Voice for the ONE PULSE assistant.
 * Speech in:  the browser's SpeechRecognition (en-IN / hi-IN) with live transcript; if unavailable, a short
 *             recording is sent to the backend (ElevenLabs speech-to-text) when the server offers it.
 * Speech out: the backend ElevenLabs proxy (no key in the browser); falls back to the browser's own voice.
 */
const SR = typeof window !== 'undefined' ? window.SpeechRecognition || window.webkitSpeechRecognition : null

export function support() {
  return {
    recognition: !!SR,
    recorder: typeof window !== 'undefined' && !!window.MediaRecorder && !!navigator.mediaDevices?.getUserMedia,
    synthesis: typeof window !== 'undefined' && 'speechSynthesis' in window,
  }
}

export const speechLang = (lang) => (lang === 'hi' ? 'hi-IN' : 'en-IN')

const ERRORS = {
  'not-allowed': 'Microphone permission was blocked. Allow the microphone for this site in your browser settings, or type instead.',
  'service-not-allowed': 'Microphone permission was blocked. Allow the microphone for this site, or type instead.',
  'no-speech': "I didn't hear anything. Tap the mic and try again.",
  'audio-capture': 'No microphone was found on this device.',
  network: 'Speech recognition needs an internet connection. You can type instead.',
}

/** Start listening. Returns { stop } . Calls onInterim(text), onFinal(text), onError(message), onEnd(). */
export function listen({ lang, onInterim, onFinal, onError, onEnd, serverStt }) {
  if (SR) {
    const rec = new SR()
    rec.lang = speechLang(lang)
    rec.interimResults = true
    rec.continuous = false
    rec.maxAlternatives = 1
    let finalText = ''
    rec.onresult = (e) => {
      let interim = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const t = e.results[i][0].transcript
        if (e.results[i].isFinal) finalText += t
        else interim += t
      }
      onInterim?.((finalText + interim).trim())
    }
    rec.onerror = (e) => onError?.(ERRORS[e.error] || 'Voice input stopped. You can type instead.')
    rec.onend = () => {
      if (finalText.trim()) onFinal?.(finalText.trim())
      onEnd?.()
    }
    try {
      rec.start()
    } catch {
      onError?.('Voice input could not start. You can type instead.')
      onEnd?.()
    }
    return { stop: () => { try { rec.stop() } catch { /* already stopped */ } }, abort: () => { try { rec.abort() } catch { /* noop */ } } }
  }
  if (serverStt && support().recorder) return record({ lang, onInterim, onFinal, onError, onEnd })
  onError?.('Voice input is not supported in this browser. Please type your question.')
  onEnd?.()
  return { stop() {}, abort() {} }
}

function record({ lang, onInterim, onFinal, onError, onEnd }) {
  let rec = null
  let stream = null
  let timer = null
  const chunks = []
  const finish = async () => {
    stream?.getTracks().forEach((t) => t.stop())
    clearTimeout(timer)
    if (!chunks.length) { onEnd?.(); return }
    onInterim?.('Understanding…')
    try {
      const out = await uploadAudio(new Blob(chunks, { type: rec?.mimeType || 'audio/webm' }), lang)
      onFinal?.(out.text)
    } catch (e) {
      onError?.(e.message || 'Could not understand the recording.')
    }
    onEnd?.()
  }
  navigator.mediaDevices.getUserMedia({ audio: true }).then((s) => {
    stream = s
    rec = new MediaRecorder(s)
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data)
    rec.onstop = finish
    rec.start()
    onInterim?.('Listening… tap stop when done')
    timer = setTimeout(() => rec?.state === 'recording' && rec.stop(), 15000)
  }).catch(() => { onError?.(ERRORS['not-allowed']); onEnd?.() })
  return { stop: () => rec?.state === 'recording' && rec.stop(), abort: () => { chunks.length = 0; rec?.state === 'recording' && rec.stop() } }
}

/** Speaks answers; remembers the last one for replay; can be interrupted at any time. */
export class Speaker {
  constructor() {
    this.audio = null
    this.url = null
    this.last = null
    this.controller = null
    this.onChange = () => {}
    this.speaking = false
  }

  set(speaking) {
    this.speaking = speaking
    this.onChange(speaking)
  }

  async speak(text, lang, { server = false } = {}) {
    this.stop()
    if (!text) return
    this.last = { text, lang }
    if (server) {
      this.controller = new AbortController()
      this.set(true)
      try {
        const blob = await requestAudio('/api/v1/voice/tts', { text, language: lang === 'hi' ? 'hi' : 'en' }, this.controller.signal)
        if (blob && blob.size) {
          if (this.url) URL.revokeObjectURL(this.url)
          this.url = URL.createObjectURL(blob)
          this.audio = new Audio(this.url)
          this.audio.onended = () => this.set(false)
          this.audio.onerror = () => this.set(false)
          await this.audio.play()
          return
        }
      } catch (e) {
        if (e?.name === 'AbortError') return
      }
    }
    this.browserSpeak(text, lang)
  }

  browserSpeak(text, lang) {
    if (!support().synthesis) { this.set(false); return }
    const u = new SpeechSynthesisUtterance(text)
    u.lang = speechLang(lang)
    const voice = window.speechSynthesis.getVoices().find((v) => v.lang?.toLowerCase().startsWith(lang === 'hi' ? 'hi' : 'en-in'))
    if (voice) u.voice = voice
    u.rate = 1
    u.onend = () => this.set(false)
    u.onerror = () => this.set(false)
    this.set(true)
    window.speechSynthesis.speak(u)
  }

  replay(opts) {
    if (this.audio && this.url) {
      this.stop(true)
      this.audio.currentTime = 0
      this.set(true)
      this.audio.play().catch(() => this.set(false))
      return
    }
    if (this.last) this.speak(this.last.text, this.last.lang, opts)
  }

  stop(keepAudio = false) {
    this.controller?.abort()
    this.controller = null
    if (this.audio) {
      this.audio.pause()
      if (!keepAudio) this.audio = null
    }
    if (support().synthesis) window.speechSynthesis.cancel()
    this.set(false)
  }
}
