import { useCallback, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import ErrorState from '../../components/ErrorState'
import LoadingState from '../../components/LoadingState'
import Modal from '../../components/Modal'
import RecommendationSummary from '../../components/RecommendationSummary'
import StatusBadge from '../../components/StatusBadge'
import { useApi } from '../../hooks/useApi'
import { getAlert, setAlertStatus } from '../../services/alertService'
import { generateRecommendation } from '../../services/recommendationService'
import type { RecommendationDetail } from '../../types/recommendation'
import { formatDateTime, formatNumber } from '../../utils/format'

interface AlertDetailModalProps {
  alertId: number
  onClose: () => void
  /** Called after the alert's status changed, so the list can refresh. */
  onChanged: () => void
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="col-6 col-md-4">
      <div className="small text-body-secondary">{label}</div>
      <div className="fw-semibold">{children}</div>
    </div>
  )
}

export default function AlertDetailModal({ alertId, onClose, onChanged }: AlertDetailModalProps) {
  const [refreshKey, setRefreshKey] = useState(0)
  const load = useCallback(() => getAlert(alertId), [alertId])
  const { data: alert, error, loading, reload } = useApi(load, refreshKey)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState<string>()
  const [generating, setGenerating] = useState(false)
  const [recommendation, setRecommendation] = useState<RecommendationDetail>()

  async function changeStatus(status: 'ACKNOWLEDGED' | 'OPEN') {
    setBusy(true)
    setActionError(undefined)
    try {
      await setAlertStatus(alertId, status)
      setRefreshKey((k) => k + 1)
      onChanged()
    } catch (err) {
      setActionError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function askAi() {
    if (!alert) return
    setGenerating(true)
    setActionError(undefined)
    try {
      setRecommendation(await generateRecommendation(alert.product_id, alert.id))
    } catch (err) {
      setActionError((err as Error).message)
    } finally {
      setGenerating(false)
    }
  }

  const resolved = alert?.status === 'RESOLVED'
  const canAskAi = alert && !resolved && alert.product.is_active && !recommendation

  return (
    <Modal
      title={alert ? `${alert.product_name} · ${alert.product_sku}` : 'Alert'}
      onClose={onClose}
      busy={busy || generating}
      size="lg"
      footer={
        alert && (
          <>
            {!resolved && alert.status === 'OPEN' && (
              <button type="button" className="btn btn-outline-secondary me-auto" disabled={busy || generating}
                onClick={() => changeStatus('ACKNOWLEDGED')}>
                <i className="bi bi-check2 me-1" aria-hidden="true" />
                Acknowledge
              </button>
            )}
            {!resolved && alert.status === 'ACKNOWLEDGED' && (
              <button type="button" className="btn btn-outline-secondary me-auto" disabled={busy || generating}
                onClick={() => changeStatus('OPEN')}>
                <i className="bi bi-arrow-counterclockwise me-1" aria-hidden="true" />
                Re-open
              </button>
            )}
            {recommendation ? (
              <Link to="/ai-insights" className="btn btn-primary">
                Review in AI Insights <i className="bi bi-arrow-right" aria-hidden="true" />
              </Link>
            ) : (
              canAskAi && (
                <button type="button" className="btn btn-primary" onClick={askAi} disabled={generating || busy}>
                  {generating ? (
                    <span className="spinner-border spinner-border-sm me-2" aria-hidden="true" />
                  ) : (
                    <i className="bi bi-stars me-1" aria-hidden="true" />
                  )}
                  {generating ? 'Analysing stock and sales…' : 'Get AI recommendation'}
                </button>
              )
            )}
          </>
        )
      }
    >
      {error && <ErrorState error={error} onRetry={reload} />}
      {!alert && loading && <LoadingState />}
      {alert && (
        <>
          {actionError && (
            <div className="alert alert-danger" role="alert">
              {actionError}
            </div>
          )}
          <div className="d-flex flex-wrap gap-2 mb-2">
            <StatusBadge kind="severity" value={alert.severity} />
            <StatusBadge kind="inventory" value={alert.alert_type} />
            <StatusBadge kind="alertStatus" value={alert.status} />
          </div>
          <p>{alert.message}</p>
          <p className="small text-body-secondary">
            Raised {formatDateTime(alert.created_at)}
            {alert.resolved_at && ` · resolved ${formatDateTime(alert.resolved_at)}`}
          </p>

          <h3 className="h6">Stock now</h3>
          <div className="row g-3 mb-3">
            <Fact label="Current stock">{formatNumber(alert.product.current_stock)} units</Fact>
            <Fact label="Status"><StatusBadge kind="inventory" value={alert.product.inventory_status} /></Fact>
            <Fact label="Reorder point / minimum">
              {formatNumber(alert.product.reorder_point)} / {formatNumber(alert.product.minimum_stock)}
            </Fact>
            <Fact label="Standard reorder quantity">{formatNumber(alert.product.reorder_quantity)}</Fact>
          </div>
          {resolved && (
            <p className="small text-body-secondary mb-0">
              Resolved automatically when stock recovered or the product was deactivated.
            </p>
          )}
          {!resolved && !alert.product.is_active && (
            <p className="small text-body-secondary mb-0">The product is inactive, so no recommendation can be made.</p>
          )}

          {generating && <LoadingState label="The AI is analysing current stock, sales and the supplier…" />}
          {recommendation && (
            <>
              <hr />
              <h3 className="h5 mb-3">
                <i className="bi bi-stars me-2 text-primary" aria-hidden="true" />
                AI recommendation
              </h3>
              <RecommendationSummary rec={recommendation} />
            </>
          )}
        </>
      )}
    </Modal>
  )
}
