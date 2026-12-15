import { Link } from 'react-router-dom'
import { api } from '../api'
import { useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Chip } from '../ui/kit'
import { ActionRow, DataTag, I } from '../ui/bits'
import { askPulse } from '../assistant/store'
import { pick, Reliability, ScoreRing, Severity, State, useLang } from './bits'

/** Home: Merchant Growth Score (A1), today's summary (Operations advisor), early warnings (A3), local idea. */
export default function HomeGrowth() {
  const { me, tick } = useApp()
  const lang = useLang()
  const r = useResource(() => api.growthOverview(), [me?.merchant_id, tick])
  const x = r.data
  if (!x) return <Card><State r={r} label="Checking your business health" /></Card>
  const s = x.score
  return (
    <>
      <div className="pc-grid pc-grid--two">
        <Card className="pg-score">
          <div className="pa-cardhead"><h2 className="pc-card__title">{lang === 'hi' ? 'आपके व्यापार का स्वास्थ्य' : 'Your business health'}</h2><DataTag mode={x.data_mode} /></div>
          <div className="pg-score__body">
            <ScoreRing score={s.score} tone={s.tone} label="Business health score" />
            <div>
              <Chip tone={s.tone}>{pick(s, 'label', lang)}</Chip>
              <p className="pc-muted pg-small">{s.periods.current} vs {s.periods.previous}</p>
              {s.improving.length > 0 && <p className="pg-good">▲ {pick(s.improving[0], 'detail', lang)}</p>}
              {s.needs_attention.map((p) => <p key={p.key} className="pg-bad">▼ {pick(p, 'detail', lang)}</p>)}
              {s.score != null && !s.needs_attention.length && !s.improving.length && <p className="pc-muted">Everything is close to last period.</p>}
            </div>
          </div>
          <details className="pc-details"><summary>View details</summary>
            <ul>{s.parts.map((p) => (
              <li key={p.key}><strong>{pick(p, 'label', lang)}</strong> — {p.available ? `${p.score}/100 (${p.points} pts of the score)` : 'not enough data, left out'} · {pick(p, 'detail', lang)}</li>
            ))}</ul>
            <p className="pc-fine">{s.method} <Reliability r={s.reliability} /></p>
          </details>
        </Card>

        <Card className="pg-today">
          <div className="pa-cardhead"><h2 className="pc-card__title">{lang === 'hi' ? 'आज की झलक' : 'Today at your shop'}</h2><Chip tone="info">{x.daily.date}</Chip></div>
          <ul className="pg-facts">{x.daily.facts.map((f) => <li key={f.key}>{lang === 'hi' ? f.hi : f.en}</li>)}</ul>
          <h3 className="pa-subtitle">{lang === 'hi' ? 'आज क्या करें' : 'What to do today'}</h3>
          <ol className="pg-todo">{x.daily.today.map((t, i) => <li key={i}><Link to={t.to}>{pick(t, 'text', lang)} →</Link></li>)}</ol>
          <button type="button" className="pc-linkbtn" onClick={() => askPulse(lang === 'hi' ? 'आज मुझे क्या करना चाहिए?' : 'What should I do today?')}>
            {I.bulb} {lang === 'hi' ? 'PULSE से पूछें' : 'Ask PULSE about today'}
          </button>
        </Card>
      </div>

      {x.warnings.items.length > 0 && (
        <Card className="pg-warn">
          <div className="pa-cardhead"><h2 className="pc-card__title">{lang === 'hi' ? 'शुरुआती चेतावनी' : 'Early warnings'}</h2>
            <Chip tone={x.warnings.status === 'ALERT' ? 'bad' : 'warn'}>{x.warnings.items.length} to check</Chip></div>
          <ul className="pg-list">
            {x.warnings.items.map((w) => (
              <li key={w.code}>
                <div><Severity s={w.severity} /> <strong>{pick(w, 'title', lang)}</strong><p className="pc-muted">{pick(w, 'detail', lang)}</p></div>
                <Link className="pc-btn is-small" to={w.action_to}>{pick(w, 'action', lang)}</Link>
              </li>
            ))}
          </ul>
          <p className="pc-fine">{x.warnings.note}</p>
        </Card>
      )}

      {x.local?.ideas?.length > 0 && (
        <Card className="pa-list">
          <h2 className="pc-card__title">{lang === 'hi' ? 'आपके इलाके के लिए सुझाव' : 'Ideas for your area'}</h2>
          {x.local.ideas.map((i) => <ActionRow key={i.to} to={i.to} icon={I.store} title={pick(i, 'text', lang)} />)}
          <p className="pc-fine">{x.local.note}</p>
        </Card>
      )}
    </>
  )
}
