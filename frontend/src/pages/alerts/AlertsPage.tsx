import { useCallback, useState } from 'react'
import EmptyState from '../../components/EmptyState'
import ErrorState from '../../components/ErrorState'
import LoadingState from '../../components/LoadingState'
import PageHeader from '../../components/PageHeader'
import StatusBadge from '../../components/StatusBadge'
import { useApi } from '../../hooks/useApi'
import { listAlerts, setAlertStatus } from '../../services/alertService'
import type { AlertListParams, AlertSeverity, AlertType } from '../../types/alert'
import { formatNumber, formatRelativeTime, humanize } from '../../utils/format'
import AlertDetailModal from './AlertDetailModal'

const MAX_ROWS = 200

type View = 'unresolved' | 'resolved' | 'all'

const VIEWS: { value: View; label: string }[] = [
  { value: 'unresolved', label: 'Needs attention' },
  { value: 'resolved', label: 'Resolved' },
  { value: 'all', label: 'All' },
]
const SEVERITIES: AlertSeverity[] = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']
const TYPES: AlertType[] = ['OUT_OF_STOCK', 'LOW_STOCK', 'STOCKOUT_RISK']

export default function AlertsPage() {
  const [view, setView] = useState<View>('unresolved')
  const [severity, setSeverity] = useState<'' | AlertSeverity>('')
  const [type, setType] = useState<'' | AlertType>('')
  const [refreshKey, setRefreshKey] = useState(0)
  const [openId, setOpenId] = useState<number | null>(null)
  const [rowBusy, setRowBusy] = useState<number | null>(null)
  const [rowError, setRowError] = useState<string>()

  // All filtering is done by the backend.
  const load = useCallback(() => {
    const params: AlertListParams = { severity: severity || undefined, alert_type: type || undefined, limit: MAX_ROWS }
    if (view === 'unresolved') params.unresolved_only = true
    if (view === 'resolved') params.status = 'RESOLVED'
    return listAlerts(params)
  }, [view, severity, type])
  const { data, error, loading, reload } = useApi(load, refreshKey)
  const refresh = () => setRefreshKey((k) => k + 1)

  async function acknowledge(id: number) {
    setRowBusy(id)
    setRowError(undefined)
    try {
      await setAlertStatus(id, 'ACKNOWLEDGED')
      refresh()
    } catch (err) {
      setRowError((err as Error).message)
    } finally {
      setRowBusy(null)
    }
  }

  const filtered = Boolean(severity || type)
  return (
    <>
      <PageHeader title="Alerts" subtitle="Low-stock and out-of-stock alerts raised by inventory monitoring" />

      <div className="card">
        <div className="card-body border-bottom d-flex flex-wrap align-items-center gap-2">
          <div className="btn-group" role="group" aria-label="Which alerts">
            {VIEWS.map((v) => (
              <button key={v.value} type="button"
                className={`btn btn-sm ${view === v.value ? 'btn-primary' : 'btn-outline-primary'}`}
                aria-pressed={view === v.value} onClick={() => setView(v.value)}>
                {v.label}
              </button>
            ))}
          </div>
          <select className="form-select form-select-sm w-auto" aria-label="Severity" value={severity}
            onChange={(e) => setSeverity(e.target.value as '' | AlertSeverity)}>
            <option value="">All severities</option>
            {SEVERITIES.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
          </select>
          <select className="form-select form-select-sm w-auto" aria-label="Alert type" value={type}
            onChange={(e) => setType(e.target.value as '' | AlertType)}>
            <option value="">All types</option>
            {TYPES.map((t) => <option key={t} value={t}>{humanize(t)}</option>)}
          </select>
        </div>

        {rowError && (
          <div className="card-body pb-0">
            <div className="alert alert-danger alert-dismissible mb-0" role="alert">
              {rowError}
              <button type="button" className="btn-close" aria-label="Dismiss" onClick={() => setRowError(undefined)} />
            </div>
          </div>
        )}
        {error && (
          <div className="card-body">
            <ErrorState error={error} onRetry={reload} />
          </div>
        )}
        {!data && loading && <LoadingState label="Loading alerts…" />}
        {data && data.length === 0 && (
          <EmptyState
            icon={view === 'unresolved' && !filtered ? 'check-circle' : 'bell-slash'}
            title={view === 'unresolved' && !filtered ? 'Nothing needs attention' : 'No alerts match'}
            message={view === 'unresolved' && !filtered ? 'Every product is above its reorder point.' : 'Try other filters.'}
          />
        )}
        {data && data.length > 0 && (
          <>
            <ul className="list-group list-group-flush">
              {data.map((a) => (
                <li key={a.id} className="list-group-item">
                  <div className="d-flex flex-wrap align-items-center gap-2">
                    <StatusBadge kind="severity" value={a.severity} />
                    <button type="button" className="btn btn-link p-0 fw-semibold text-decoration-none"
                      onClick={() => setOpenId(a.id)}>
                      {a.product_name}
                    </button>
                    <span className="small text-body-secondary">{a.product_sku}</span>
                    {a.status !== 'OPEN' && <StatusBadge kind="alertStatus" value={a.status} />}
                    <span className="ms-auto small text-body-secondary" title={a.created_at}>
                      {formatRelativeTime(a.created_at)}
                    </span>
                  </div>
                  <div className="d-flex flex-wrap align-items-center gap-2 mt-1">
                    <span className="small text-body-secondary me-auto">{a.message}</span>
                    {a.status === 'OPEN' && (
                      <button type="button" className="btn btn-sm btn-outline-secondary" disabled={rowBusy === a.id}
                        onClick={() => acknowledge(a.id)}>
                        {rowBusy === a.id ? (
                          <span className="spinner-border spinner-border-sm" aria-label="Saving" />
                        ) : (
                          <>
                            <i className="bi bi-check2 me-1" aria-hidden="true" />
                            Acknowledge
                          </>
                        )}
                      </button>
                    )}
                    <button type="button" className="btn btn-sm btn-outline-primary" onClick={() => setOpenId(a.id)}>
                      {a.status === 'RESOLVED' ? 'Details' : (
                        <>
                          <i className="bi bi-stars me-1" aria-hidden="true" />
                          Details &amp; AI
                        </>
                      )}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
            <div className="card-footer small text-body-secondary bg-body">
              {formatNumber(data.length)} alert{data.length === 1 ? '' : 's'}
              {data.length === MAX_ROWS && ` (latest ${MAX_ROWS})`} · alerts resolve automatically when stock recovers
              {loading && <span className="spinner-border spinner-border-sm ms-2" aria-label="Refreshing" />}
            </div>
          </>
        )}
      </div>

      {openId !== null && (
        <AlertDetailModal alertId={openId} onClose={() => setOpenId(null)} onChanged={refresh} />
      )}
    </>
  )
}
