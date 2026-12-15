import { api } from '../api'
import { humanCode, when } from '../format'
import { useApp } from '../store'
import { useResource } from '../useResource'
import { Card, Empty, ErrorState, Loading, SectionHead } from '../ui/kit'

export default function History() {
  const { me, tick } = useApp()
  const r = useResource(() => api.audit(), [me?.merchant_id, tick])
  return (
    <>
      <SectionHead kicker="What happened?" title="Every decision, who made it and when." />
      {r.loading && !r.data && <Loading />}
      <ErrorState error={r.error} onRetry={r.reload} />
      {r.data && (r.data.items.length === 0 ? <Empty title="Nothing yet" /> : (
        <Card>
          <ol className="pc-timeline">
            {r.data.items.map((a, i) => (
              <li key={i}>
                <time>{when(a.at)}</time>
                <strong>{humanCode(a.action)}</strong>
                <span className="pc-muted">{a.actor} · {a.entity_id}</span>
                {a.detail?.status && <span className="pc-muted"> · {humanCode(a.detail.status)}</span>}
                {a.detail?.verdict && <span className="pc-muted"> · verdict {humanCode(a.detail.verdict)}</span>}
              </li>
            ))}
          </ol>
        </Card>
      ))}
    </>
  )
}
