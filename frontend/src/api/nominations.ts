import { apiRequest } from './client'
import type { ReadinessLevel, RuleResult } from './dashboard'

export interface TalentSearchItem {
  id: string
  display_name: string
  division: string | null
  function_name: string | null
  location: string | null
  associated_position_count: number
}

export interface NominationMutationRead {
  id: string
  position_id: string
  talent_id: string | null
  display_name: string | null
  readiness: ReadinessLevel
  source_type: 'DROPDOWN' | 'MANUAL'
  manual_input: string | null
  nomination_note: string | null
  cross_gb: boolean
  cross_function: boolean
  sort_order: number
  version: number
  reminders: RuleResult[]
}

export interface CreateNominationPayload {
  readiness: ReadinessLevel
  source_type: 'DROPDOWN' | 'MANUAL'
  talent_id?: string
  manual_input?: string
  nomination_note?: string | null
}

export interface UpdateNominationPayload {
  version: number
  position_id?: string
  readiness?: ReadinessLevel
  manual_input?: string
  nomination_note?: string | null
  cross_gb?: boolean
  cross_function?: boolean
  sort_order?: number
  calibration_year?: number
}

const jsonHeaders = { 'Content-Type': 'application/json' }

export function searchTalents(
  query: string,
  positionId: string,
  signal?: AbortSignal,
) {
  const params = new URLSearchParams({ q: query.trim(), position_id: positionId })
  return apiRequest<TalentSearchItem[]>(`/talents/search?${params.toString()}`, {
    signal,
  })
}

export function createNomination(
  positionId: string,
  payload: CreateNominationPayload,
) {
  return apiRequest<NominationMutationRead>(`/positions/${positionId}/nominations`, {
    method: 'POST',
    headers: jsonHeaders,
    body: JSON.stringify(payload),
  })
}

export function updateNomination(
  nominationId: string,
  payload: UpdateNominationPayload,
) {
  return apiRequest<NominationMutationRead>(`/nominations/${nominationId}`, {
    method: 'PATCH',
    headers: jsonHeaders,
    body: JSON.stringify(payload),
  })
}

export function deleteNomination(nominationId: string, version: number) {
  return apiRequest<void>(`/nominations/${nominationId}`, {
    method: 'DELETE',
    headers: { 'If-Match': `"${version}"` },
  })
}
