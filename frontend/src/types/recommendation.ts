import type { DecimalString, IsoDateTime } from './common'
import type { AlertSeverity, AlertType } from './alert'
import type { InventoryStatus } from './inventory'
import type { SalesTrend } from './sales'

export type RiskLevel = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'
export type Urgency = 'IMMEDIATE' | 'SOON' | 'ROUTINE' | 'NONE'
export type RecommendationStatus = 'PENDING_REVIEW' | 'ACCEPTED' | 'REJECTED'

/** Item of GET /api/ai/recommendations. `risk_level` is decided by backend rules. */
export interface Recommendation {
  id: number
  product_id: number
  product_sku: string
  product_name: string
  alert_id: number | null
  risk_level: RiskLevel
  urgency: Urgency
  recommendation: string
  suggested_quantity: number
  reasoning: string[]
  status: RecommendationStatus
  model_name: string
  created_at: IsoDateTime
}

/** Query parameters of GET /api/ai/recommendations */
export interface RecommendationListParams {
  product_id?: number
  status?: RecommendationStatus
  risk_level?: RiskLevel
  skip?: number
  limit?: number
}

/** Snapshot of the backend-computed data the LLM was given (stored with the recommendation). */
export interface RecommendationContext {
  as_of: IsoDateTime
  product: {
    sku: string
    name: string
    category: string
    unit_cost: DecimalString
    current_stock: number
    reorder_point: number
    minimum_stock: number
    reorder_quantity: number
    inventory_status: InventoryStatus
  }
  sales: {
    units_sold_7d: number
    units_sold_30d: number
    average_daily_sales_7d: DecimalString
    average_daily_sales_30d: DecimalString
    days_remaining: DecimalString | null
    trend: SalesTrend
    daily_units_last_30d: number[]
  }
  supplier: { name: string; lead_time_days: number; is_active: boolean } | null
  alert: { alert_type: AlertType; severity: AlertSeverity } | null
  /** Decided by backend rules; the LLM only explains it. */
  risk: {
    risk_level: RiskLevel
    at_or_below_reorder_point: boolean
    at_or_below_minimum_stock: boolean
    expected_demand_during_lead_time: DecimalString | null
    stock_covers_lead_time: boolean | null
  }
  quantity_guidance: { min_quantity: number; max_quantity: number }
}

/** Response of GET /api/ai/recommendations/{id} and POST .../generate */
export interface RecommendationDetail extends Recommendation {
  prompt_version: string
  prompt_tokens: number | null
  completion_tokens: number | null
  context: RecommendationContext
}
