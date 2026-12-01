import type { Alert, AlertDetail, AlertListParams } from '../types/alert'
import { apiGet, apiPatch } from './api'

export const listAlerts = (params?: AlertListParams) => apiGet<Alert[]>('/alerts', { ...params })

export const getAlert = (id: number) => apiGet<AlertDetail>(`/alerts/${id}`)

/** Acknowledge or re-open an alert. Resolving is automatic (when stock recovers). */
export const setAlertStatus = (id: number, status: 'ACKNOWLEDGED' | 'OPEN') =>
  apiPatch<AlertDetail>(`/alerts/${id}`, { status })
