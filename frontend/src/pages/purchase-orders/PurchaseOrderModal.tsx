import { useCallback, useState, type FormEvent } from 'react'
import ErrorState from '../../components/ErrorState'
import LoadingState from '../../components/LoadingState'
import Modal from '../../components/Modal'
import StatusBadge from '../../components/StatusBadge'
import { useApi } from '../../hooks/useApi'
import { approvePurchaseOrder, getPurchaseOrder, rejectPurchaseOrder } from '../../services/purchaseOrderService'
import type { PurchaseOrderDetail } from '../../types/purchaseOrder'
import { formatDateTime, formatMoney, formatNumber, humanize } from '../../utils/format'
import { readLocal, writeLocal } from '../../utils/storage'

const APPROVER_KEY = 'smartstock.approverName'

interface PurchaseOrderModalProps {
  orderId: number
  onClose: () => void
  /** Called after the order was approved or rejected. */
  onChanged: () => void
}

type Decision = 'approve' | 'reject'

/** Approve / reject, shown in the always-visible modal footer. The backend checks the approver. */
function DecisionForm({ order, onDone, onClose }: {
  order: PurchaseOrderDetail
  onDone: () => void
  onClose: () => void
}) {
  const [decision, setDecision] = useState<Decision>('approve')
  const [approver, setApprover] = useState(() => readLocal(APPROVER_KEY))
  const [note, setNote] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string>()

  async function submit(e: FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError(undefined)
    try {
      if (decision === 'approve') await approvePurchaseOrder(order.id, approver.trim(), note.trim())
      else await rejectPurchaseOrder(order.id, approver.trim(), note.trim())
      writeLocal(APPROVER_KEY, approver.trim())
      onDone()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={submit} className="w-100">
      {error && (
        <div className="alert alert-danger py-2 small" role="alert">
          {error}
        </div>
      )}
      <div className="d-flex flex-wrap align-items-end gap-2">
        <div className="btn-group" role="group" aria-label="Decision">
          <input type="radio" className="btn-check" name="po-decision" id="po-decision-approve"
            checked={decision === 'approve'} onChange={() => setDecision('approve')} />
          <label className="btn btn-outline-success" htmlFor="po-decision-approve">Approve</label>
          <input type="radio" className="btn-check" name="po-decision" id="po-decision-reject"
            checked={decision === 'reject'} onChange={() => setDecision('reject')} />
          <label className="btn btn-outline-danger" htmlFor="po-decision-reject">Reject</label>
        </div>
        <div>
          <label className="form-label small mb-1" htmlFor="po-approver">Your name (approver)</label>
          <input id="po-approver" className="form-control form-control-sm" style={{ width: '12rem' }} required
            maxLength={100} autoComplete="name" value={approver} onChange={(e) => setApprover(e.target.value)} />
        </div>
        <div className="flex-grow-1" style={{ minWidth: '12rem' }}>
          <label className="form-label small mb-1" htmlFor="po-note">
            {decision === 'approve' ? 'Comment (optional)' : 'Reason for rejecting'}
          </label>
          <input id="po-note" className="form-control form-control-sm" maxLength={1000}
            required={decision === 'reject'} minLength={decision === 'reject' ? 3 : undefined}
            value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
        <button type="button" className="btn btn-outline-secondary" onClick={onClose} disabled={saving}>
          Close
        </button>
        <button type="submit" className={`btn ${decision === 'approve' ? 'btn-success' : 'btn-danger'}`} disabled={saving}>
          {saving && <span className="spinner-border spinner-border-sm me-2" aria-hidden="true" />}
          {decision === 'approve' ? `Approve ${formatMoney(order.total_amount)}` : 'Reject order'}
        </button>
      </div>
      <p className="small text-body-secondary mt-2 mb-0">
        Only names on the approver list can decide. Approving does not send the order or change stock.
      </p>
    </form>
  )
}

export default function PurchaseOrderModal({ orderId, onClose, onChanged }: PurchaseOrderModalProps) {
  const [refreshKey, setRefreshKey] = useState(0)
  const load = useCallback(() => getPurchaseOrder(orderId), [orderId])
  const { data: po, error, loading, reload } = useApi(load, refreshKey)
  const deciding = po && (po.status === 'DRAFT' || po.status === 'PENDING_APPROVAL')

  function decided() {
    setRefreshKey((k) => k + 1)
    onChanged()
  }

  return (
    <Modal
      title={po ? po.po_number : 'Purchase order'}
      onClose={onClose}
      size="lg"
      footer={
        deciding ? (
          <DecisionForm order={po} onDone={decided} onClose={onClose} />
        ) : (
          <button type="button" className="btn btn-outline-secondary" onClick={onClose}>
            Close
          </button>
        )
      }
    >
      {error && <ErrorState error={error} onRetry={reload} />}
      {!po && loading && <LoadingState />}
      {po && (
        <>
          <div className="d-flex flex-wrap align-items-center gap-2 mb-3">
            <StatusBadge kind="purchaseOrder" value={po.status} />
            <span className="small text-body-secondary">
              Created {formatDateTime(po.created_at)}
              {po.approved_at && ` · approved ${formatDateTime(po.approved_at)}`}
            </span>
          </div>

          <div className="row g-3 mb-3">
            <div className="col-md-6">
              <h3 className="h6">Supplier</h3>
              <div className="fw-semibold">{po.supplier.name}</div>
              <div className="small">
                <i className="bi bi-envelope me-1" aria-hidden="true" />
                {po.supplier.email}
              </div>
              {po.supplier.phone && (
                <div className="small">
                  <i className="bi bi-telephone me-1" aria-hidden="true" />
                  {po.supplier.phone}
                </div>
              )}
              <div className="small text-body-secondary">Lead time {formatNumber(po.supplier.lead_time_days)} days</div>
            </div>
            <div className="col-md-6 text-md-end">
              <h3 className="h6">Order total</h3>
              <div className="fs-3 fw-semibold">{formatMoney(po.total_amount)}</div>
              <div className="small text-body-secondary">
                {formatNumber(po.item_count)} line{po.item_count === 1 ? '' : 's'} · computed by SmartStock
              </div>
            </div>
          </div>

          <h3 className="h6">Line items</h3>
          <div className="table-responsive mb-3">
            <table className="table table-sm align-middle mb-0">
              <thead>
                <tr>
                  <th scope="col">Product</th>
                  <th scope="col" className="text-end">Quantity</th>
                  <th scope="col" className="text-end">Unit price</th>
                  <th scope="col" className="text-end">Line total</th>
                </tr>
              </thead>
              <tbody>
                {po.items.map((i) => (
                  <tr key={i.id}>
                    <td>
                      <div className="fw-semibold">{i.product_name}</div>
                      <div className="small text-body-secondary">
                        {i.product_sku}
                        {i.recommendation_id !== null && (
                          <>
                            {' · '}
                            <i className="bi bi-stars" aria-hidden="true" /> from AI recommendation #{i.recommendation_id}
                          </>
                        )}
                      </div>
                    </td>
                    <td className="text-end tabular-nums">{formatNumber(i.quantity)}</td>
                    <td className="text-end tabular-nums">{formatMoney(i.unit_price)}</td>
                    <td className="text-end tabular-nums fw-semibold">{formatMoney(i.total_price)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h3 className="h6">History</h3>
          <ol className="list-unstyled mb-0">
            {po.status_history.map((h, idx) => (
              <li key={idx} className="d-flex gap-2 mb-2">
                <i className="bi bi-circle-fill small text-body-secondary mt-1" style={{ fontSize: '0.5rem' }} aria-hidden="true" />
                <div>
                  <div>
                    <strong>{humanize(h.to_status)}</strong>
                    {h.changed_by && <> by {h.changed_by}</>}
                    <span className="small text-body-secondary"> · {formatDateTime(h.created_at)}</span>
                  </div>
                  {h.comment && <div className="small text-body-secondary">{h.comment}</div>}
                </div>
              </li>
            ))}
          </ol>
        </>
      )}
    </Modal>
  )
}
