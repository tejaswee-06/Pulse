import { useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api, isPlanLocked } from '../api'
import { toast, useApp } from '../store'
import { resetConversation, setAssistant, useAssistant } from './store'
import { listen, Speaker, support } from './voice'

/** Which existing page the merchant is on — sent with every question so answers fit the page. */
export function pageOf(pathname) {
  const p = pathname.replace(/\/+$/, '')
  if (p === '/app' || p === '') return 'home'
  if (p.startsWith('/app/insights/products')) return 'products'
  if (p.startsWith('/app/settings/loyalty')) return 'loyalty'
  if (p.startsWith('/app/settings/expenses')) return 'money'
  const m = p.match(/^\/app\/([a-z]+)(\/.+)?$/)
  if (!m) return 'home'
  const [, root, rest] = m
  if (root === 'customers' && rest) return 'customer'
  if (root === 'campaigns' && rest && rest !== '/new') return 'campaign'
  return root
}

const PROMPTS = {
  home: [['What should I do today?', 'आज मुझे क्या करना चाहिए?'], ['How is my business doing?', 'मेरा व्यापार कैसा चल रहा है?']],
  customers: [['Who should I target?', 'मुझे किन ग्राहकों पर ध्यान देना चाहिए?'], ['Which customers may not return?', 'कौन से ग्राहक शायद वापस न आएँ?']],
  customer: [['How many points does this customer have?', 'इस ग्राहक के पास कितने पॉइंट हैं?']],
  payments: [['Why are payment failures increasing?', 'भुगतान फ़ेल क्यों बढ़ रहे हैं?'], ['How are my payments doing?', 'मेरे भुगतान कैसे चल रहे हैं?']],
  campaigns: [['Which campaign should I run?', 'मुझे कौन सा कैंपेन चलाना चाहिए?'], ['Bring back inactive customers', 'जो ग्राहक नहीं आ रहे उन्हें वापस लाओ']],
  campaign: [['Is this campaign ready?', 'क्या यह कैंपेन तैयार है?']],
  results: [['How did my campaign perform?', 'मेरा कैंपेन कैसा रहा?']],
  monitor: [['Is my campaign data accurate?', 'क्या कैंपेन का डेटा सही है?']],
  insights: [['Why did my profit decrease?', 'मेरा मुनाफ़ा क्यों कम हुआ?'], ['How much am I spending on discounts?', 'मैं छूट पर कितना ख़र्च कर रहा हूँ?']],
  products: [['What should I promote?', 'मुझे क्या प्रमोट करना चाहिए?'], ['What is running low on stock?', 'कौन सा स्टॉक कम है?']],
  loyalty: [['How many rewards were redeemed?', 'कितने रिवॉर्ड रिडीम हुए?'], ['Create a loyalty offer', 'एक लॉयल्टी ऑफ़र बनाओ']],
  settings: [['Which plan am I on?', 'मेरा प्लान कौन सा है?']],
  money: [['Why did my profit decrease?', 'मेरा मुनाफ़ा क्यों कम हुआ?']],
}
const AGENTS = [['auto', 'Auto', 'ऑटो'], ['cfo', 'Money', 'पैसा'], ['cmo', 'Marketing', 'मार्केटिंग'], ['ops', 'Operations', 'संचालन']]
const AGENT_NAME = { cfo: 'Money advisor', cmo: 'Marketing advisor', ops: 'Operations advisor' }
const SOURCE = { GEMINI_GROUNDED: 'Gemini · from your PULSE data', LLM_GROUNDED: 'AI · from your PULSE data', PULSE_DATA_FALLBACK: 'From your PULSE data' }

const MicIcon = ({ on }) => (
  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" aria-hidden="true">
    {on ? <rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor" /> : <path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3" />}
  </svg>
)

let seq = 0
const id = () => `m${Date.now()}_${seq++}`

/** The ONE PULSE assistant: on every page, text + voice, English/Hindi, CFO/CMO/Ops roles. */
export default function Assistant({ mode = 'floating' }) {
  const a = useAssistant()
  const { me } = useApp()
  const nav = useNavigate()
  const { pathname } = useLocation()
  const page = pageOf(pathname)
  const [text, setText] = useState('')
  const [interim, setInterim] = useState('')
  const [listening, setListening] = useState(false)
  const [speaking, setSpeaking] = useState(false)
  const [voiceCfg, setVoiceCfg] = useState(null)
  const [voiceErr, setVoiceErr] = useState(null)
  const speaker = useMemo(() => new Speaker(), [])
  const recRef = useRef(null)
  const listRef = useRef(null)
  const inline = mode === 'page'
  const open = inline || a.open
  const uiLang = a.language === 'hi' ? 'hi' : 'en'
  const lastLang = [...a.messages].reverse().find((m) => m.role === 'assistant')?.language
  const voiceLang = a.language === 'auto' ? (lastLang === 'hi' ? 'hi' : me?.language === 'hi' ? 'hi' : 'en') : a.language === 'hi' ? 'hi' : 'en'
  const sup = support()

  useEffect(() => { speaker.onChange = setSpeaking; return () => speaker.stop() }, [speaker])
  useEffect(() => {
    if (open && me && !voiceCfg) api.voiceConfig().then(setVoiceCfg).catch(() => setVoiceCfg({ entitled: false, tts_provider: 'BROWSER' }))
  }, [open, me, voiceCfg])
  useEffect(() => { listRef.current?.scrollTo?.({ top: 1e6, behavior: 'smooth' }) }, [a.messages.length, interim])
  useEffect(() => {
    if (!open || inline) return undefined
    const esc = (e) => e.key === 'Escape' && setAssistant({ open: false })
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [open, inline])
  useEffect(() => {
    if (a.pendingAsk && me) {
      const q = a.pendingAsk
      setAssistant({ pendingAsk: null })
      send(q, 'text')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a.pendingAsk, me])

  async function send(q, channel = 'text') {
    const message = (q || '').trim()
    if (!message || a.busy) return
    speaker.stop()
    const history = a.messages.filter((m) => !m.error).slice(-10).map((m) => ({ role: m.role, content: m.text.slice(0, 1200) }))
    setAssistant((s) => ({ messages: [...s.messages, { id: id(), role: 'user', text: message, channel }], busy: true }))
    setText('')
    try {
      const r = await api.copilotChat({ message, history, language: a.language, page, agent: a.agent, channel })
      const msg = { id: id(), role: 'assistant', text: r.message, points: r.key_points || [], actions: r.actions || [],
        source: r.source, agent: r.agent, language: r.language, speak: r.speak, channel }
      setAssistant((s) => ({ messages: [...s.messages, msg], busy: false }))
      if (!a.muted && (channel === 'voice' || a.autoSpeak)) speakMsg(msg)
    } catch (e) {
      const text2 = isPlanLocked(e) || e.status === 429 ? e.message : e.message || 'Something went wrong.'
      setAssistant((s) => ({ messages: [...s.messages, { id: id(), role: 'assistant', text: text2, error: true }], busy: false }))
    }
  }

  function speakMsg(m) {
    if (a.muted) return
    speaker.speak(m.speak || m.text, m.language === 'hi' ? 'hi' : 'en', { server: voiceCfg?.tts_provider === 'ELEVENLABS' && voiceCfg?.entitled })
  }

  function toggleMic() {
    setVoiceErr(null)
    if (listening) { recRef.current?.stop(); return }
    if (voiceCfg && !voiceCfg.entitled) { setVoiceErr('Voice is part of the Growth plan. Typing works on every plan.'); return }
    speaker.stop()                                // interrupt: the merchant talking stops PULSE talking
    setListening(true)
    setInterim('')
    recRef.current = listen({
      lang: voiceLang,
      serverStt: voiceCfg?.stt_fallback === 'ELEVENLABS',
      onInterim: setInterim,
      onFinal: (t) => { setInterim(''); send(t, 'voice') },
      onError: (m) => setVoiceErr(m),
      onEnd: () => { setListening(false); setInterim('') },
    })
  }

  async function act(action) {
    try {
      if (action.type === 'OPEN_PAGE' || action.type === 'RUN_SIMULATION') {
        nav(action.to)
        if (!inline && window.innerWidth < 760) setAssistant({ open: false })
      } else if (action.type === 'CREATE_CAMPAIGN_DRAFT') {
        const c = await api.copilotDraft({ objective: action.objective })
        toast('Draft campaign prepared. Run its readiness check before approving.', 'ok')
        nav(`/app/campaigns/${c.campaign_id}`)
      } else if (action.type === 'CREATE_REWARD_DRAFT') {
        await api.copilotRewardDraft({ audience: action.audience, reward_type: action.reward_type, value: action.value,
          points_cost: action.points_cost || 0, name: action.name })
        toast('Reward saved as a draft. Review and switch it on in Loyalty.', 'ok')
        nav('/app/settings/loyalty')
      }
    } catch (e) {
      toast(e.message || 'Could not do that.', 'bad')
    }
  }

  if (!me) return null
  const prompts = PROMPTS[page] || PROMPTS.home
  const panel = (
    <section className={`pg-assist ${inline ? 'is-inline' : 'is-floating'}`} aria-label="Ask PULSE assistant">
      <header className="pg-assist__head">
        <div>
          <strong>{uiLang === 'hi' ? 'PULSE से पूछें' : 'Ask PULSE'}</strong>
          <small>{uiLang === 'hi' ? 'आपके दुकान के डेटा से जवाब' : 'Answers from your own shop data'} · {page}</small>
        </div>
        <div className="pg-assist__lang" role="group" aria-label="Language">
          {[['auto', 'Auto'], ['en', 'EN'], ['hi', 'हिं']].map(([k, v]) => (
            <button key={k} type="button" aria-pressed={a.language === k} onClick={() => setAssistant({ language: k })}>{v}</button>
          ))}
        </div>
        {!inline && <button type="button" className="pg-assist__close" aria-label="Close assistant" onClick={() => { speaker.stop(); setAssistant({ open: false }) }}>×</button>}
      </header>
      <div className="pg-assist__agents" role="group" aria-label="Advisor">
        {AGENTS.map(([k, en, hi]) => (
          <button key={k} type="button" aria-pressed={a.agent === k} onClick={() => setAssistant({ agent: k })}>{uiLang === 'hi' ? hi : en}</button>
        ))}
      </div>
      <div className="pg-assist__list" ref={listRef} aria-live="polite">
        {a.messages.length === 0 && (
          <div className="pg-assist__hello">
            <p>{uiLang === 'hi' ? 'नमस्ते! अपनी दुकान के बारे में कुछ भी पूछें — टाइप करें या 🎤 दबाकर बोलें (हिंदी या English)।'
              : 'Hi! Ask anything about your shop — type, or tap 🎤 and speak in English or Hindi.'}</p>
            <p className="pc-fine">PULSE answers only from your verified records. It can prepare drafts, but nothing starts without your approval.</p>
          </div>
        )}
        {a.messages.map((m) => (
          <div key={m.id} className={`pg-msg is-${m.role}${m.error ? ' is-error' : ''}`}>
            {m.role === 'user' && m.channel === 'voice' && <span className="pg-msg__tag">🎤</span>}
            <p className="pg-msg__text">{m.text}</p>
            {m.points?.length > 0 && <ul className="pg-msg__points">{m.points.map((pt, i) => <li key={i}>{pt}</li>)}</ul>}
            {m.actions?.length > 0 && (
              <div className="pg-msg__actions">{m.actions.map((x) => <button key={x.ref} type="button" className="pc-btn is-small" onClick={() => act(x)}>{x.label}</button>)}</div>
            )}
            {m.role === 'assistant' && !m.error && (
              <div className="pg-msg__meta">
                <span>{AGENT_NAME[m.agent] || 'PULSE'} · {SOURCE[m.source] || ''}</span>
                <button type="button" onClick={() => speakMsg(m)} aria-label="Play this answer aloud" disabled={a.muted}>🔊 Replay</button>
              </div>
            )}
          </div>
        ))}
        {interim && <div className="pg-msg is-user is-interim"><p className="pg-msg__text">{interim}</p></div>}
        {a.busy && <div className="pg-msg is-assistant is-typing"><span className="pc-spinner" aria-hidden="true" /> {uiLang === 'hi' ? 'आपके रिकॉर्ड देख रहा हूँ…' : 'Checking your records…'}</div>}
      </div>
      <div className="pg-assist__prompts">
        {prompts.map(([en, hi]) => <button key={en} type="button" className="pg-chip" onClick={() => send(uiLang === 'hi' ? hi : en)}>{uiLang === 'hi' ? hi : en}</button>)}
      </div>
      {voiceErr && <p className="pg-assist__err" role="alert">{voiceErr}</p>}
      <form className="pg-assist__input" onSubmit={(e) => { e.preventDefault(); send(text) }}>
        <button type="button" className={`pg-mic${listening ? ' is-on' : ''}`} onClick={toggleMic}
          aria-pressed={listening} aria-label={listening ? 'Stop listening' : 'Speak your question'} disabled={!sup.recognition && !(sup.recorder && voiceCfg?.stt_fallback)}>
          <MicIcon on={listening} />
        </button>
        <label className="sr-only" htmlFor={`ask-${mode}`}>Your question</label>
        <input id={`ask-${mode}`} value={text} maxLength={1200} onChange={(e) => setText(e.target.value)}
          placeholder={listening ? (uiLang === 'hi' ? 'सुन रहा हूँ…' : 'Listening…') : uiLang === 'hi' ? 'अपना सवाल लिखें…' : 'Type your question…'} />
        <button className="pc-btn is-primary is-small" disabled={a.busy || !text.trim()}>{uiLang === 'hi' ? 'भेजें' : 'Send'}</button>
      </form>
      <div className="pg-assist__controls">
        <button type="button" onClick={() => setAssistant({ muted: !a.muted })} aria-pressed={a.muted}>{a.muted ? '🔇 Voice off' : '🔈 Voice on'}</button>
        <button type="button" onClick={() => setAssistant({ autoSpeak: !a.autoSpeak })} aria-pressed={!!a.autoSpeak}>{a.autoSpeak ? 'Read all answers' : 'Read voice answers only'}</button>
        {speaking && <button type="button" onClick={() => speaker.stop()}>⏹ Stop</button>}
        <button type="button" onClick={() => { speaker.stop(); resetConversation() }}>New chat</button>
        <span className="pc-fine">{voiceCfg ? (voiceCfg.tts_provider === 'ELEVENLABS' ? 'Voice: ElevenLabs' : 'Voice: browser') : ''}</span>
      </div>
    </section>
  )
  if (inline) return panel
  return (
    <>
      {!open && (
        <button type="button" className="pg-fab" onClick={() => setAssistant({ open: true })} aria-label="Ask PULSE — open assistant">
          <MicIcon /> <span>{uiLang === 'hi' ? 'PULSE से पूछें' : 'Ask PULSE'}</span>
        </button>
      )}
      {open && panel}
    </>
  )
}
