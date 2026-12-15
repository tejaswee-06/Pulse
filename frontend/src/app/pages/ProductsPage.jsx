import Products from '../sections/Products'
import { BackLink } from '../ui/bits'
import CampaignPicker from './CampaignPicker'
import ProductsGrowth from '../growth/ProductsGrowth'

export default function ProductsPage() {
  return (
    <div className="pa-page">
      <BackLink to="/app/insights">Insights</BackLink>
      <ProductsGrowth />
      <CampaignPicker label="Campaign to measure products against" onlyWithResults />
      <Products />
    </div>
  )
}
