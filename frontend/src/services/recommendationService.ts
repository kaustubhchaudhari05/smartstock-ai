import type { Recommendation, RecommendationDetail, RecommendationListParams } from '../types/recommendation'
import { apiGet, apiPost } from './api'

export const listRecommendations = (params?: RecommendationListParams) =>
  apiGet<Recommendation[]>('/ai/recommendations', { ...params })

export const getRecommendation = (id: number) => apiGet<RecommendationDetail>(`/ai/recommendations/${id}`)

/**
 * Ask the AI for a recommendation (takes a few seconds). The backend computes every figure,
 * validates the answer and saves it; AI failures come back as 429 / 502 / 503 / 504 with a message.
 */
export const generateRecommendation = (productId: number, alertId?: number) =>
  apiPost<RecommendationDetail>('/ai/recommendations/generate', { product_id: productId, alert_id: alertId })
