import api from './api'

export function getDashboardSummary(params) {
  return api.get('/dashboard/summary', { params })
}
