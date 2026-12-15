import { useEffect } from 'react'
import { api } from '../api'
import { VERDICT } from '../format'
import { setApp, useApp } from '../store'
import { useResource } from '../useResource'

/** Choose which campaign a page shows. Defaults to a running or finished campaign. */
export default function CampaignPicker({ label = 'Campaign', onlyWithResults = false, value, onChange, prefer = 'COMPLETED' }) {
  const { me, tick, campaignId } = useApp()
  const r = useResource(() => api.campaigns(), [me?.merchant_id, tick])
  let items = r.data?.items || []
  if (onlyWithResults) items = items.filter((c) => ['RUNNING', 'COMPLETED'].includes(c.status))
  const current = value ?? campaignId
  const other = prefer === 'COMPLETED' ? 'RUNNING' : 'COMPLETED'
  const first = (items.find((c) => c.status === prefer) || items.find((c) => c.status === other) || items[0])?.campaign_id
  useEffect(() => {
    if (value === undefined && first && !items.some((c) => c.campaign_id === campaignId)) setApp({ campaignId: first })
  }, [first, campaignId, value]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!items.length) return null
  return (
    <label className="pc-campaignbar pa-picker">
      <span>{label}</span>
      <select value={current || ''} onChange={(e) => (onChange ? onChange(e.target.value) : setApp({ campaignId: e.target.value }))}>
        {items.map((c) => <option key={c.campaign_id} value={c.campaign_id}>{c.name} — {c.verdict ? VERDICT[c.verdict].label : c.status.toLowerCase().replace('_', ' ')}</option>)}
      </select>
    </label>
  )
}
