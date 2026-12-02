import type { IsoDateTime } from './common'
import type { InventoryStatus } from './inventory'

/** STOCKOUT_RISK: predictive (hourly sales check), stock above the reorder point but it will not last until a delivery. */
export type AlertType = 'LOW_STOCK' | 'OUT_OF_STOCK' | 'STOCKOUT_RISK'
export type AlertSeverity = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'
export type AlertStatus = 'OPEN' | 'ACKNOWLEDGED' | 'RESOLVED'

/** Item of GET /api/alerts */
export interface Alert {
  id: number
  product_id: number
  product_sku: string
  product_name: string
  alert_type: AlertType
  severity: AlertSeverity
  message: string
  status: AlertStatus
  created_at: IsoDateTime
  resolved_at: IsoDateTime | null
}

/** Query parameters of GET /api/alerts */
export interface AlertListParams {
  status?: AlertStatus
  unresolved_only?: boolean
  alert_type?: AlertType
  severity?: AlertSeverity
  product_id?: number
  skip?: number
  limit?: number
}

/** Response of GET /api/alerts/{id}: the alert plus the product's live stock. */
export interface AlertDetail extends Alert {
  product: {
    current_stock: number
    reorder_point: number
    minimum_stock: number
    reorder_quantity: number
    inventory_status: InventoryStatus
    is_active: boolean
  }
}
