import type { ReactNode } from 'react'
import type { RecommendationDetail } from '../types/recommendation'
import { formatDateTime, formatNumber } from '../utils/format'
import StatusBadge from './StatusBadge'

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="col-6 col-md-4">
      <div className="small text-body-secondary">{label}</div>
      <div className="fw-semibold">{children}</div>
    </div>
  )
}

const yesNo = (value: boolean | null, yes: string, no: string, unknown = 'Unknown') =>
  value === null ? unknown : value ? yes : no

/**
 * An AI recommendation next to the backend figures it was based on (the stored context
 * snapshot), so a reviewer can check the explanation against the numbers.
 */
export default function RecommendationSummary({ rec }: { rec: RecommendationDetail }) {
  const { product, sales, supplier, risk, quantity_guidance: range } = rec.context
  return (
    <div>
      <div className="d-flex flex-wrap align-items-center gap-2 mb-2">
        <StatusBadge kind="risk" value={rec.risk_level} prefix="Risk" />
        <StatusBadge kind="urgency" value={rec.urgency} />
        <StatusBadge kind="recommendationStatus" value={rec.status} />
      </div>
      <p className="fs-6 mb-2">{rec.recommendation}</p>
      <div className="d-flex align-items-baseline gap-2 mb-3">
        <span className="text-body-secondary">Suggested order</span>
        <span className="fs-4 fw-semibold">{formatNumber(rec.suggested_quantity)}</span>
        <span className="text-body-secondary">
          units (allowed {formatNumber(range.min_quantity)}–{formatNumber(range.max_quantity)})
        </span>
      </div>

      <h3 className="h6">Why</h3>
      <ul className="mb-3">
        {rec.reasoning.map((point, i) => (
          <li key={i}>{point}</li>
        ))}
      </ul>

      <h3 className="h6">Figures the AI was given <span className="fw-normal text-body-secondary small">(computed by SmartStock)</span></h3>
      <div className="row g-3 mb-3">
        <Fact label="Current stock">{formatNumber(product.current_stock)} units</Fact>
        <Fact label="Reorder point / minimum">
          {formatNumber(product.reorder_point)} / {formatNumber(product.minimum_stock)}
        </Fact>
        <Fact label="Days of stock left">{sales.days_remaining ?? 'No recent sales'}</Fact>
        <Fact label="Avg daily demand (30 days)">{sales.average_daily_sales_30d}</Fact>
        <Fact label="Sales trend"><StatusBadge kind="trend" value={sales.trend} /></Fact>
        <Fact label="Supplier lead time">
          {supplier ? `${formatNumber(supplier.lead_time_days)} days (${supplier.name})` : 'No supplier'}
        </Fact>
        <Fact label="Demand during lead time">{risk.expected_demand_during_lead_time ?? 'Unknown'}</Fact>
        <Fact label="Stock lasts until delivery">
          {yesNo(risk.stock_covers_lead_time, 'Yes', 'No')}
        </Fact>
        <Fact label="Standard reorder quantity">{formatNumber(product.reorder_quantity)}</Fact>
      </div>

      <p className="small text-body-secondary mb-0">
        <i className="bi bi-stars me-1" aria-hidden="true" />
        {rec.model_name} · {formatDateTime(rec.created_at)}
        {rec.prompt_tokens !== null && ` · ${formatNumber(rec.prompt_tokens + (rec.completion_tokens ?? 0))} tokens`}
        {' · '}risk level decided by business rules; a person must approve any order.
      </p>
    </div>
  )
}
