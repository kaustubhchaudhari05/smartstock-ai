import { useCallback, useState } from 'react'
import EmptyState from '../../components/EmptyState'
import ErrorState from '../../components/ErrorState'
import LoadingState from '../../components/LoadingState'
import PageHeader from '../../components/PageHeader'
import StatCard from '../../components/StatCard'
import StatusBadge from '../../components/StatusBadge'
import { useApi } from '../../hooks/useApi'
import { getPurchaseOrderSummary, listPurchaseOrders } from '../../services/purchaseOrderService'
import type { PurchaseOrderStatus } from '../../types/purchaseOrder'
import { formatDateTime, formatMoney, formatNumber, humanize } from '../../utils/format'
import PurchaseOrderModal from './PurchaseOrderModal'

const MAX_ROWS = 200
const loadSummary = () => getPurchaseOrderSummary()

export default function PurchaseOrdersPage() {
  const [status, setStatus] = useState<'' | PurchaseOrderStatus>('')
  const [refreshKey, setRefreshKey] = useState(0)
  const [openId, setOpenId] = useState<number | null>(null)

  const summary = useApi(loadSummary, refreshKey)
  const loadOrders = useCallback(() => listPurchaseOrders({ status: status || undefined, limit: MAX_ROWS }), [status])
  const orders = useApi(loadOrders, refreshKey)
  const s = summary.data
  const refresh = () => setRefreshKey((k) => k + 1)

  return (
    <>
      <PageHeader title="Purchase Orders" subtitle="Draft orders from AI recommendations, approval decisions and order status" />

      {summary.error && (
        <div className="mb-3">
          <ErrorState error={summary.error} onRetry={summary.reload} />
        </div>
      )}
      {s && (
        <>
          <div className="row g-3 mb-3">
            <div className="col-6 col-xl-4">
              <StatCard label="Awaiting your decision" icon="hourglass-split" color="warning"
                value={formatNumber(s.awaiting_decision_count)}
                hint={`${formatMoney(s.awaiting_decision_amount)} in drafts`} />
            </div>
            <div className="col-6 col-xl-4">
              <StatCard label="Approved" icon="check2-circle" color="success"
                value={formatNumber(s.approved_count)} hint={formatMoney(s.approved_amount)} />
            </div>
            <div className="col-12 col-xl-4">
              <StatCard label="All orders" icon="receipt" value={formatNumber(s.total_orders)} />
            </div>
          </div>
          <div className="d-flex flex-wrap gap-2 mb-3" role="group" aria-label="Filter by status">
            <button type="button" className={`btn btn-sm ${status === '' ? 'btn-primary' : 'btn-outline-secondary'}`}
              aria-pressed={status === ''} onClick={() => setStatus('')}>
              All <span className="badge text-bg-light ms-1">{formatNumber(s.total_orders)}</span>
            </button>
            {s.by_status.filter((b) => b.order_count > 0).map((b) => (
              <button key={b.status} type="button"
                className={`btn btn-sm ${status === b.status ? 'btn-primary' : 'btn-outline-secondary'}`}
                aria-pressed={status === b.status} onClick={() => setStatus(b.status)}
                title={formatMoney(b.total_amount)}>
                {humanize(b.status)} <span className="badge text-bg-light ms-1">{formatNumber(b.order_count)}</span>
              </button>
            ))}
          </div>
        </>
      )}

      <div className="card">
        {orders.error && (
          <div className="card-body">
            <ErrorState error={orders.error} onRetry={orders.reload} />
          </div>
        )}
        {!orders.data && orders.loading && <LoadingState label="Loading purchase orders…" />}
        {orders.data && orders.data.length === 0 && (
          <EmptyState icon="receipt" title={status ? `No ${humanize(status).toLowerCase()} orders` : 'No purchase orders yet'}
            message="Accept an AI recommendation on the AI Insights page to draft one." />
        )}
        {orders.data && orders.data.length > 0 && (
          <div className="table-responsive">
            <table className="table table-hover align-middle mb-0">
              <thead>
                <tr>
                  <th scope="col">Order</th>
                  <th scope="col" className="d-none d-md-table-cell">Supplier</th>
                  <th scope="col" className="text-end">Total</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="d-none d-lg-table-cell">Created</th>
                  <th scope="col" className="d-none d-sm-table-cell"><span className="visually-hidden">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {orders.data.map((o) => {
                  const awaiting = o.status === 'DRAFT' || o.status === 'PENDING_APPROVAL'
                  return (
                    <tr key={o.id}>
                      <td>
                        <button type="button" className="btn btn-link p-0 fw-semibold text-decoration-none text-nowrap"
                          onClick={() => setOpenId(o.id)}>
                          {o.po_number}
                        </button>
                        <div className="small text-body-secondary">
                          {formatNumber(o.item_count)} line{o.item_count === 1 ? '' : 's'}
                          <span className="d-md-none"> · {o.supplier_name}</span>
                        </div>
                      </td>
                      <td className="d-none d-md-table-cell">{o.supplier_name}</td>
                      <td className="text-end tabular-nums fw-semibold">{formatMoney(o.total_amount)}</td>
                      <td><StatusBadge kind="purchaseOrder" value={o.status} /></td>
                      <td className="d-none d-lg-table-cell small text-body-secondary">{formatDateTime(o.created_at)}</td>
                      {/* on phones the order number opens the order, so this column is hidden */}
                      <td className="text-end d-none d-sm-table-cell">
                        <button type="button" className={`btn btn-sm ${awaiting ? 'btn-primary' : 'btn-outline-secondary'}`}
                          onClick={() => setOpenId(o.id)}>
                          {awaiting ? 'Review' : 'Details'}
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {openId !== null && <PurchaseOrderModal orderId={openId} onClose={() => setOpenId(null)} onChanged={refresh} />}
    </>
  )
}
