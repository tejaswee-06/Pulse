import { useEffect } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { setApp, useApp } from '../store'
import Create from '../sections/Create'
import { BackLink } from '../ui/bits'

export default function CampaignNewPage() {
  const { prefill } = useApp()
  const [params] = useSearchParams()
  const idea = params.get('idea')
  useEffect(() => {
    if (!idea || prefill?.campaign_objective === idea) return
    api.recommendations().then((r) => {
      const rec = r.recommendations.find((x) => x.campaign_objective === idea)
      if (rec) setApp({ prefill: rec })
    }).catch(() => {})
  }, [idea]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="pa-page">
      <BackLink to="/app/campaigns">Campaigns</BackLink>
      <Create />
    </div>
  )
}
