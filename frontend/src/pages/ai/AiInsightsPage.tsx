import { useCallback, useMemo, useState } from 'react'
import EmptyState from '../../components/EmptyState'
import ErrorState from '../../components/ErrorState'
import LoadingState from '../../components/LoadingState'
import PageHeader from '../../components/PageHeader'
import StatusBadge from '../../components/StatusBadge'
import { useApi } from '../../hooks/useApi'
import { getInventoryOverview } from '../../services/inventoryService'
import { generateRecommendation, listRecommendations } from '../../services/recommendationService'
import type { Recommendation, RecommendationStatus, RiskLevel } from '../../types/recommendation'
import { formatNumber, formatRelativeTime, humanize } from '../../utils/format'
import RecommendationModal from './RecommendationModal'

const MAX_ROWS = 200
const RISKS: RiskLevel[] = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']
const VIEWS: { value: '' | RecommendationStatus; label: string }[] = [
  { value: 'PENDING_REVIEW', label: 'Pending review' },
  { value: 'ACCEPTED', label: 'Accepted' },
  { value: '', label: 'All' },
]

const loadInventory = () => getInventoryOverview()
// Latest recommendations of every status, to show each product's most recent AI result.
const loadAllRecommendations = () => listRecommendations({ limit: MAX_ROWS })

/** Products at or below their reorder point, with their latest AI recommendation (if any). */
function RiskOverview({ refreshKey, onOpen, onGenerated }: {
  refreshKey: number
  onOpen: (id: number) => void
  onGenerated: (id: number) => void
}) {
  const inventory = useApi(loadInventory, refreshKey)
  const recs = useApi(loadAllRecommendations, refreshKey)
  const [generatingFor, setGeneratingFor] = useState<number | null>(null)
  const [error, setError] = useState<string>()

  const latestByProduct = useMemo(() => {
    const map = new Map<number, Recommendation>()
    for (const r of recs.data ?? []) if (!map.has(r.product_id)) map.set(r.product_id, r) // newest first
    return map
  }, [recs.data])
  const atRisk = (inventory.data?.items ?? []).filter((i) => i.inventory_status !== 'HEALTHY')
  const s = inventory.data?.summary

  async function generate(productId: number) {
    setGeneratingFor(productId)
    setError(undefined)
    try {
      const rec = await generateRecommendation(productId)
      onGenerated(rec.id)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setGeneratingFor(null)
    }
  }

  return (
    <div className="card mb-4">
      <div className="card-header bg-body d-flex flex-wrap align-items-center gap-2">
        <h2 className="h6 mb-0 me-auto">Inventory risk overview</h2>
        {s && (
          <span className="small text-body-secondary">
            {formatNumber(s.out_of_stock_count)} out of stock · {formatNumber(s.low_stock_count)} low stock
          </span>
        )}
      </div>
      {error && (
        <div className="card-body pb-0">
          <div className="alert alert-danger alert-dismissible mb-0" role="alert">
            {error}
            <button type="button" className="btn-close" aria-label="Dismiss" onClick={() => setError(undefined)} />
          </div>
        </div>
      )}
      {inventory.error && (
        <div className="card-body">
          <ErrorState error={inventory.error} onRetry={inventory.reload} />
        </div>
      )}
      {!inventory.data && inventory.loading && <LoadingState />}
      {inventory.data && atRisk.length === 0 && (
        <EmptyState icon="check-circle" title="No products at risk" message="Every product is above its reorder point." />
      )}
      {inventory.data && atRisk.length > 0 && (
        <div className="table-responsive">
          <table className="table table-hover align-middle mb-0">
            <thead>
              <tr>
                <th scope="col">Product</th>
                <th scope="col" className="text-end">Stock</th>
                <th scope="col" className="d-none d-sm-table-cell">Status</th>
                <th scope="col" className="d-none d-md-table-cell">Latest AI recommendation</th>
                <th scope="col"><span className="visually-hidden">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {atRisk.map((i) => {
                const rec = latestByProduct.get(i.product_id)
                return (
                  <tr key={i.product_id}>
                    <td>
                      <div className="fw-semibold">{i.name}</div>
                      <div className="small text-body-secondary">{i.sku}</div>
                      {/* on phones the status column is hidden; show the badge here instead */}
                      <div className="d-sm-none mt-1"><StatusBadge kind="inventory" value={i.inventory_status} /></div>
                    </td>
                    <td className="text-end text-nowrap">
                      <span className="fw-semibold">{formatNumber(i.current_stock)}</span>
                      <div className="small text-body-secondary">reorder at {formatNumber(i.reorder_point)}</div>
                    </td>
                    <td className="d-none d-sm-table-cell"><StatusBadge kind="inventory" value={i.inventory_status} /></td>
                    <td className="d-none d-md-table-cell">
                      {rec ? (
                        <div className="d-flex flex-wrap align-items-center gap-1">
                          <StatusBadge kind="risk" value={rec.risk_level} prefix="Risk" />
                          <StatusBadge kind="recommendationStatus" value={rec.status} />
                          <span className="small text-body-secondary">{formatRelativeTime(rec.created_at)}</span>
                        </div>
                      ) : (
                        <span className="small text-body-secondary">None yet</span>
                      )}
                    </td>
                    <td className="text-end text-nowrap">
                      {rec?.status === 'PENDING_REVIEW' ? (
                        <button type="button" className="btn btn-sm btn-primary" onClick={() => onOpen(rec.id)}>
                          Review
                        </button>
                      ) : rec?.status === 'ACCEPTED' ? (
                        // An order was already drafted: don't invite a second one by default.
                        <div className="d-flex flex-column align-items-end gap-1">
                          <button type="button" className="btn btn-sm btn-outline-secondary" onClick={() => onOpen(rec.id)}>
                            <i className="bi bi-receipt me-1" aria-hidden="true" />
                            Order drafted
                          </button>
                          <button type="button" className="btn btn-link btn-sm p-0" disabled={generatingFor !== null}
                            onClick={() => generate(i.product_id)}>
                            {generatingFor === i.product_id ? 'Analysing…' : 'Ask AI again'}
                          </button>
                        </div>
                      ) : (
                        <button type="button" className="btn btn-sm btn-outline-primary"
                          disabled={generatingFor !== null} onClick={() => generate(i.product_id)}>
                          {generatingFor === i.product_id ? (
                            <span className="spinner-border spinner-border-sm me-1" aria-hidden="true" />
                          ) : (
                            <i className="bi bi-stars me-1" aria-hidden="true" />
                          )}
                          {generatingFor === i.product_id ? (
                            'Analysing…'
                          ) : (
                            <>
                              <span className="d-none d-sm-inline">Get AI recommendation</span>
                              <span className="d-sm-none">Ask AI</span>
                            </>
                          )}
                        </button>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function RecommendationList({ refreshKey, onOpen }: { refreshKey: number; onOpen: (id: number) => void }) {
  const [view, setView] = useState<'' | RecommendationStatus>('PENDING_REVIEW')
  const [risk, setRisk] = useState<'' | RiskLevel>('')
  const load = useCallback(
    () => listRecommendations({ status: view || undefined, risk_level: risk || undefined, limit: MAX_ROWS }),
    [view, risk],
  )
  const { data, error, loading, reload } = useApi(load, refreshKey)

  return (
    <div className="card">
      <div className="card-header bg-body d-flex flex-wrap align-items-center gap-2">
        <h2 className="h6 mb-0 me-auto">AI recommendations</h2>
        <div className="btn-group" role="group" aria-label="Recommendation status">
          {VIEWS.map((v) => (
            <button key={v.label} type="button"
              className={`btn btn-sm ${view === v.value ? 'btn-primary' : 'btn-outline-primary'}`}
              aria-pressed={view === v.value} onClick={() => setView(v.value)}>
              {v.label}
            </button>
          ))}
        </div>
        <select className="form-select form-select-sm w-auto" aria-label="Risk level" value={risk}
          onChange={(e) => setRisk(e.target.value as '' | RiskLevel)}>
          <option value="">All risk levels</option>
          {RISKS.map((r) => <option key={r} value={r}>{humanize(r)}</option>)}
        </select>
      </div>
      {error && (
        <div className="card-body">
          <ErrorState error={error} onRetry={reload} />
        </div>
      )}
      {!data && loading && <LoadingState />}
      {data && data.length === 0 && (
        <EmptyState icon="stars" title={view === 'PENDING_REVIEW' ? 'Nothing to review' : 'No recommendations match'}
          message="Ask the AI about a product in the risk overview above, or from an alert." />
      )}
      {data && data.length > 0 && (
        <ul className="list-group list-group-flush">
          {data.map((r) => (
            <li key={r.id} className="list-group-item">
              <div className="d-flex flex-wrap align-items-center gap-2 mb-1">
                <StatusBadge kind="risk" value={r.risk_level} prefix="Risk" />
                <span className="fw-semibold">{r.product_name}</span>
                <span className="small text-body-secondary">{r.product_sku}</span>
                <StatusBadge kind="recommendationStatus" value={r.status} />
                <span className="ms-auto small text-body-secondary" title={r.created_at}>
                  {formatRelativeTime(r.created_at)}
                </span>
              </div>
              <div className="d-flex flex-wrap align-items-center gap-2">
                <span className="me-auto">{r.recommendation}</span>
                <StatusBadge kind="urgency" value={r.urgency} />
                <span className="small text-body-secondary text-nowrap">
                  Suggested <strong className="text-body">{formatNumber(r.suggested_quantity)}</strong> units
                </span>
                <button type="button" className={`btn btn-sm ${r.status === 'PENDING_REVIEW' ? 'btn-primary' : 'btn-outline-secondary'}`}
                  onClick={() => onOpen(r.id)}>
                  {r.status === 'PENDING_REVIEW' ? 'Review' : 'Details'}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export default function AiInsightsPage() {
  const [refreshKey, setRefreshKey] = useState(0)
  const [openId, setOpenId] = useState<number | null>(null)
  const refresh = () => setRefreshKey((k) => k + 1)

  return (
    <>
      <PageHeader
        title="AI Insights"
        subtitle="AI explains the risk and suggests an order; you decide. Every figure is computed by SmartStock."
      />
      <RiskOverview refreshKey={refreshKey} onOpen={setOpenId}
        onGenerated={(id) => {
          refresh()
          setOpenId(id)
        }} />
      <RecommendationList refreshKey={refreshKey} onOpen={setOpenId} />
      {openId !== null && (
        <RecommendationModal recommendationId={openId} onClose={() => setOpenId(null)} onChanged={refresh} />
      )}
    </>
  )
}
