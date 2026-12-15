import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import '../styles/app.css'
import AppShell from './AppShell'
import HomePage from './pages/HomePage'

// Each page is its own route (and its own code chunk). No scrolling dashboard.
const CustomersPage = lazy(() => import('./pages/CustomersPage'))
const CustomerDetailPage = lazy(() => import('./pages/CustomerDetailPage'))
const PaymentsPage = lazy(() => import('./pages/PaymentsPage'))
const InsightsPage = lazy(() => import('./pages/InsightsPage'))
const InsightDetailPage = lazy(() => import('./pages/InsightDetailPage'))
const ProductsPage = lazy(() => import('./pages/ProductsPage'))
const CampaignsPage = lazy(() => import('./pages/CampaignsPage'))
const CampaignNewPage = lazy(() => import('./pages/CampaignNewPage'))
const CampaignDetailPage = lazy(() => import('./pages/CampaignDetailPage'))
const MonitorPage = lazy(() => import('./pages/MonitorPage'))
const ResultsPage = lazy(() => import('./pages/ResultsPage'))
const CopilotPage = lazy(() => import('./pages/CopilotPage'))
const PaytmInternalPage = lazy(() => import('./pages/PaytmInternalPage'))
const SettingsPage = lazy(() => import('./pages/SettingsPage'))
const SettingsDetailPage = lazy(() => import('./pages/SettingsDetailPage'))

export default function AppRoot() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<HomePage />} />
        <Route path="customers" element={<Lazy><CustomersPage /></Lazy>} />
        <Route path="customers/:key" element={<Lazy><CustomerDetailPage /></Lazy>} />
        <Route path="payments" element={<Lazy><PaymentsPage /></Lazy>} />
        <Route path="insights" element={<Lazy><InsightsPage /></Lazy>} />
        <Route path="insights/products" element={<Lazy><ProductsPage /></Lazy>} />
        <Route path="insights/:id" element={<Lazy><InsightDetailPage /></Lazy>} />
        <Route path="campaigns" element={<Lazy><CampaignsPage /></Lazy>} />
        <Route path="campaigns/new" element={<Lazy><CampaignNewPage /></Lazy>} />
        <Route path="campaigns/:id" element={<Lazy><CampaignDetailPage /></Lazy>} />
        <Route path="monitor" element={<Lazy><MonitorPage /></Lazy>} />
        <Route path="results" element={<Lazy><ResultsPage /></Lazy>} />
        <Route path="results/:id" element={<Lazy><ResultsPage /></Lazy>} />
        <Route path="copilot" element={<Lazy><CopilotPage /></Lazy>} />
        <Route path="paytm" element={<Lazy><PaytmInternalPage /></Lazy>} />
        <Route path="settings" element={<Lazy><SettingsPage /></Lazy>} />
        <Route path="settings/:section" element={<Lazy><SettingsDetailPage /></Lazy>} />
        <Route path="*" element={<Navigate to="/app" replace />} />
      </Route>
    </Routes>
  )
}

function Lazy({ children }) {
  return <Suspense fallback={<p className="pc-state">Loading…</p>}>{children}</Suspense>
}
