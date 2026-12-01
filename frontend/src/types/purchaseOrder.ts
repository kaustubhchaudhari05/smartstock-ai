import type { DecimalString, IsoDateTime } from './common'

export type PurchaseOrderStatus =
  | 'DRAFT'
  | 'PENDING_APPROVAL'
  | 'APPROVED'
  | 'REJECTED'
  | 'SENT'
  | 'RECEIVED'
  | 'CANCELLED'

export interface PurchaseOrderStatusTotal {
  status: PurchaseOrderStatus
  order_count: number
  total_amount: DecimalString
}

/** Response of GET /api/purchase-orders/summary (all values computed by the backend). */
export interface PurchaseOrderSummary {
  awaiting_decision_count: number
  awaiting_decision_amount: DecimalString
  approved_count: number
  approved_amount: DecimalString
  total_orders: number
  by_status: PurchaseOrderStatusTotal[]
}

/** Item of GET /api/purchase-orders */
export interface PurchaseOrder {
  id: number
  po_number: string
  supplier_id: number
  supplier_name: string
  status: PurchaseOrderStatus
  /** Sum of line totals, computed by the backend. */
  total_amount: DecimalString
  item_count: number
  created_at: IsoDateTime
  approved_at: IsoDateTime | null
}

export interface PurchaseOrderItem {
  id: number
  product_id: number
  product_sku: string
  product_name: string
  quantity: number
  unit_price: DecimalString
  /** quantity x unit_price, computed by the backend. */
  total_price: DecimalString
  recommendation_id: number | null
}

export interface PurchaseOrderStatusChange {
  from_status: PurchaseOrderStatus | null
  to_status: PurchaseOrderStatus
  changed_by: string | null
  comment: string | null
  created_at: IsoDateTime
}

/** Response of GET /api/purchase-orders/{id} (and of create / approve / reject). */
export interface PurchaseOrderDetail extends PurchaseOrder {
  supplier: { id: number; name: string; email: string; phone: string | null; lead_time_days: number }
  items: PurchaseOrderItem[]
  /** Oldest first. */
  status_history: PurchaseOrderStatusChange[]
}

/**
 * Body of POST /api/purchase-orders: either from a recommendation (optional overrides) or
 * explicit lines for one supplier. The backend computes every total.
 */
export type PurchaseOrderCreate =
  | { recommendation_id: number; quantity?: number; unit_price?: DecimalString; supplier_id?: number }
  | { supplier_id: number; items: { product_id: number; quantity: number; unit_price?: DecimalString }[] }
