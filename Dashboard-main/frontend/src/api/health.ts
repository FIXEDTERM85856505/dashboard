import { apiRequest } from './client'

export interface HealthStatus {
  status: 'ok' | 'degraded'
  application: 'ok'
  database: 'ok' | 'unavailable'
}

export function getHealth() {
  return apiRequest<HealthStatus>('/health')
}
