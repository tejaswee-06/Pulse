import { Link } from 'react-router-dom'
import { useApp } from '../store'
import Monitor from '../sections/Monitor'
import CampaignPicker from './CampaignPicker'

export default function MonitorPage() {
  const { campaignId } = useApp()
  return (
    <div className="pa-page">
      <CampaignPicker label="Campaign" onlyWithResults prefer="RUNNING" />
      <Monitor />
      {campaignId && <p><Link className="pc-btn is-small" to={`/app/campaigns/${campaignId}`}>Open campaign details →</Link></p>}
    </div>
  )
}
