import { useCallback, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import ErrorState from '../../components/ErrorState'
import LoadingState from '../../components/LoadingState'
import Modal from '../../components/Modal'
import RecommendationSummary from '../../components/RecommendationSummary'
import { useApi } from '../../hooks/useApi'
import { createPurchaseOrder } from '../../services/purchaseOrderService'
import { getRecommendation } from '../../services/recommendationService'
import type { PurchaseOrderDetail } from '../../types/purchaseOrder'
import type { RecommendationDetail } from '../../types/recommendation'
import { formatMoney, formatNumber } from '../../utils/format'

interface RecommendationModalProps {
  recommendationId: number
  onClose: () => void
  /** Called after the recommendation was accepted (a draft order was created). */
  onChanged: () => void
}

interface DraftOrderFormProps {
  rec: RecommendationDetail
  onCreated: (po: PurchaseOrderDetail) => void
  onClose: () => void
}

/**
 * Human decision, shown in the always-visible modal footer: accept the recommendation by
 * drafting a purchase order. Nothing is sent to the supplier; the order still needs approval.
 */
function DraftOrderForm({ rec, onCreated, onClose }: DraftOrderFormProps) {
  const [quantity, setQuantity] = useState(rec.suggested_quantity > 0 ? String(rec.suggested_quantity) : '')
  const [unitPrice, setUnitPrice] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string>()
  const supplier = rec.context.supplier
  const blocked = !supplier
    ? 'This product has no supplier. Assign one on the Products page before ordering.'
    : !supplier.is_active
      ? `${supplier.name} is inactive. Assign an active supplier on the Products page before ordering.`
      : undefined

  async function submit(e: FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError(undefined)
    try {
      onCreated(
        await createPurchaseOrder({
          recommendation_id: rec.id,
          quantity: Number(quantity),
          // Empty = the product's current unit cost, chosen by the backend.
          unit_price: unitPrice.trim() || undefined,
        }),
      )
    } catch (err) {
      setError((err as Error).message)
      setSaving(false)
    }
  }

  return (
    <form onSubmit={submit} className="w-100">
      {(error || blocked) && (
        <div className={`alert ${error ? 'alert-danger' : 'alert-warning'} py-2 small`} role="alert">
          {error ?? blocked}
        </div>
      )}
      <div className="d-flex flex-wrap align-items-end gap-2">
        <div>
          <label className="form-label small mb-1" htmlFor="po-qty">Order quantity</label>
          <input id="po-qty" className="form-control form-control-sm" style={{ width: '8rem' }} type="number"
            required min="1" max="1000000" step="1" value={quantity} onChange={(e) => setQuantity(e.target.value)}
            title={`AI suggested ${formatNumber(rec.suggested_quantity)}`} />
        </div>
        <div>
          <label className="form-label small mb-1" htmlFor="po-price">Unit price (₹)</label>
          <input id="po-price" className="form-control form-control-sm" style={{ width: '9rem' }} type="number"
            min="0" step="0.01" inputMode="decimal" placeholder={formatMoney(rec.context.product.unit_cost)}
            value={unitPrice} onChange={(e) => setUnitPrice(e.target.value)}
            title="Leave empty to use the product's current unit cost" />
        </div>
        <div className="small text-body-secondary pb-1 me-auto">
          from <strong className="text-body">{supplier?.name ?? 'no supplier'}</strong> · draft only, needs approval
        </div>
        <button type="button" className="btn btn-outline-secondary" onClick={onClose} disabled={saving}>
          Close
        </button>
        <button type="submit" className="btn btn-primary" disabled={saving || Boolean(blocked)}>
          {saving && <span className="spinner-border spinner-border-sm me-2" aria-hidden="true" />}
          Accept &amp; create draft order
        </button>
      </div>
    </form>
  )
}

export default function RecommendationModal({ recommendationId, onClose, onChanged }: RecommendationModalProps) {
  const [refreshKey, setRefreshKey] = useState(0)
  const load = useCallback(() => getRecommendation(recommendationId), [recommendationId])
  const { data: rec, error, loading, reload } = useApi(load, refreshKey)
  const [order, setOrder] = useState<PurchaseOrderDetail>()

  function created(po: PurchaseOrderDetail) {
    setOrder(po)
    setRefreshKey((k) => k + 1)
    onChanged()
  }

  const deciding = rec?.status === 'PENDING_REVIEW' && !order
  return (
    <Modal
      title={rec ? `${rec.product_name} · ${rec.product_sku}` : 'AI recommendation'}
      onClose={onClose}
      size="lg"
      footer={
        deciding ? (
          <DraftOrderForm rec={rec} onCreated={created} onClose={onClose} />
        ) : (
          <>
            {order && (
              <Link to="/purchase-orders" className="btn btn-primary">
                Go to Purchase Orders <i className="bi bi-arrow-right" aria-hidden="true" />
              </Link>
            )}
            <button type="button" className="btn btn-outline-secondary" onClick={onClose}>
              Close
            </button>
          </>
        )
      }
    >
      {error && <ErrorState error={error} onRetry={reload} />}
      {!rec && loading && <LoadingState />}
      {order && (
        <div className="alert alert-success" role="status">
          <i className="bi bi-check-circle me-2" aria-hidden="true" />
          Draft <strong>{order.po_number}</strong> created for {order.supplier_name}:{' '}
          {formatNumber(order.items[0]?.quantity ?? 0)} units, total <strong>{formatMoney(order.total_amount)}</strong>.
          It now waits for approval on the Purchase Orders page.
        </div>
      )}
      {rec && (
        <>
          <RecommendationSummary rec={rec} />
          {rec.status === 'ACCEPTED' && !order && (
            <p className="text-body-secondary mt-3 mb-0">
              <i className="bi bi-check2-circle me-1" aria-hidden="true" />
              This recommendation was accepted and turned into a purchase order draft.
            </p>
          )}
        </>
      )}
    </Modal>
  )
}
