import { useNavigate } from 'react-router-dom'
import { api, setSession } from '../api'
import { setApp, useApp } from '../store'
import { Card, ModeBadge } from '../ui/kit'
import { ActionRow, Greeting, I } from '../ui/bits'

export const SECTIONS = {
  shop: { title: 'Shop details', sub: 'Change your shop name, UPI ID and campaign budget.', icon: I.store },
  data: { title: "Your shop's data", sub: 'See where your business information comes from and when it was last updated.', icon: I.data },
  payments: { title: 'Upload a Paytm statement', sub: 'Bring payments in from a Paytm CSV.', icon: I.data },
  integrations: { title: 'Payments & integrations', sub: 'What is connected to Paytm, what is simulated and what needs credentials.', icon: I.card },
  plan: { title: 'Your plan', sub: 'Starter, Growth or Pro — features, usage and billing.', icon: I.star },
  loyalty: { title: 'Loyalty & rewards', sub: 'Points, tiers, reward offers and redemptions.', icon: I.repeat },
  referrals: { title: 'Refer a merchant', sub: 'Invite another shop and earn a reward when they are set up.', icon: I.users },
  network: { title: 'Partner shops', sub: 'Team up with nearby shops for joint offers.', icon: I.store },
  expenses: { title: 'Expenses & profit', sub: 'Add rent, staff and other costs to see real profit.', icon: I.rupee },
  notifications: { title: 'Notifications', sub: 'Choose which updates you\'d like to receive.', icon: I.bell },
  language: { title: 'Language', sub: 'Choose the language you prefer.', icon: I.globe },
  currency: { title: 'Currency', sub: 'Choose how money is displayed.', icon: I.rupee },
  privacy: { title: 'Privacy and data', sub: 'Understand how your shop and customer information is used.', icon: I.shield },
  security: { title: 'Account security', sub: 'Manage your sign-in and account protection.', icon: I.lock },
  activity: { title: 'What happened?', sub: 'Every change and decision, who made it and when.', icon: I.history },
  help: { title: 'Help and support', sub: 'Guides and answers to common questions.', icon: I.help },
  about: { title: 'About PULSE', sub: 'What PULSE is and what it is not.', icon: I.info },
}
const GROUPS = [['Your shop', ['shop', 'data', 'integrations', 'payments']], ['Grow your shop', ['plan', 'loyalty', 'referrals', 'network', 'expenses']], ['Your preferences', ['notifications', 'language', 'currency']],
  ['Your privacy and safety', ['privacy', 'security', 'activity']], ['Need a hand?', ['help', 'about']]]

export default function SettingsPage() {
  const { me } = useApp()
  const nav = useNavigate()
  const initials = (me?.display_name || 'P').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase()
  const signOut = async () => {
    try { await api.logout() } catch { /* already signed out */ }
    setSession(null)
    setApp({ me: null, campaignId: null, prefill: null })
    nav('/app')
  }
  return (
    <div className="pa-page">
      <Greeting kicker="Settings" lede="Make PULSE work the way you like." small="Manage your shop details, account and preferences all in one place.">
        {(n) => <>Let's set things up, {n}! <span aria-hidden="true">⚙️</span></>}
      </Greeting>
      <Card className="pa-profile">
        <span className="pa-avatar" aria-hidden="true">{initials}</span>
        <div><strong>{me?.display_name}</strong><small>Shop {me?.role === 'OWNER' ? 'owner' : me?.role?.toLowerCase()} · {me?.actor?.replace(/^user:/, '')}</small>
          <ModeBadge mode={me?.data_mode} /></div>
        <ActionRow to="/app/settings/shop" title="Edit your profile" />
      </Card>
      {GROUPS.map(([title, keys]) => (
        <Card key={title} className="pa-list">
          <h2 className="pc-card__title">{title}</h2>
          {keys.map((k) => <ActionRow key={k} to={`/app/settings/${k}`} icon={SECTIONS[k].icon} title={SECTIONS[k].title} sub={SECTIONS[k].sub} />)}
        </Card>
      ))}
      <button className="pc-btn" onClick={signOut}>Sign out</button>
    </div>
  )
}
