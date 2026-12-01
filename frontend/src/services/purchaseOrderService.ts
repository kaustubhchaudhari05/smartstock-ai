import type {
  PurchaseOrder,
  PurchaseOrderCreate,
  PurchaseOrderDetail,
  PurchaseOrderStatus,
  PurchaseOrderSummary,
} from '../types/purchaseOrder'
import { apiGet, apiPatch, apiPost } from './api'

export const getPurchaseOrderSummary = (params?: { supplier_id?: number }) =>
  apiGet<PurchaseOrderSummary>('/purchase-orders/summary', params)

export const listPurchaseOrders = (params?: { status?: PurchaseOrderStatus; supplier_id?: number; skip?: number; limit?: number }) =>
  apiGet<PurchaseOrder[]>('/purchase-orders', params)

export const getPurchaseOrder = (id: number) => apiGet<PurchaseOrderDetail>(`/purchase-orders/${id}`)

/** Creates a DRAFT (never sent to the supplier). From a recommendation, it becomes ACCEPTED. */
export const createPurchaseOrder = (data: PurchaseOrderCreate) => apiPost<PurchaseOrderDetail>('/purchase-orders', data)

/**
 * Human approval. `approver` must be listed in the backend's PO_APPROVERS (403 otherwise).
 * Approval re-checks supplier and products; it never changes stock or contacts the supplier.
 */
export const approvePurchaseOrder = (id: number, approver: string, comment?: string) =>
  apiPatch<PurchaseOrderDetail>(`/purchase-orders/${id}/approve`, { approver, comment: comment || undefined })

/** Rejection needs a reason (3-1000 characters). */
export const rejectPurchaseOrder = (id: number, approver: string, reason: string) =>
  apiPatch<PurchaseOrderDetail>(`/purchase-orders/${id}/reject`, { approver, reason })
