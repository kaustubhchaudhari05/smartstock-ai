import { Route, Routes } from 'react-router'
import AppLayout from './layouts/AppLayout'
import AiInsightsPage from './pages/ai/AiInsightsPage'
import AlertsPage from './pages/alerts/AlertsPage'
import DashboardPage from './pages/DashboardPage'
import InventoryPage from './pages/inventory/InventoryPage'
import NotFoundPage from './pages/NotFoundPage'
import ProductsPage from './pages/products/ProductsPage'
import PurchaseOrdersPage from './pages/purchase-orders/PurchaseOrdersPage'
import SalesPage from './pages/sales/SalesPage'

export default function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<DashboardPage />} />
        <Route path="products" element={<ProductsPage />} />
        <Route path="inventory" element={<InventoryPage />} />
        <Route path="sales" element={<SalesPage />} />
        <Route path="alerts" element={<AlertsPage />} />
        <Route path="ai-insights" element={<AiInsightsPage />} />
        <Route path="purchase-orders" element={<PurchaseOrdersPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}
