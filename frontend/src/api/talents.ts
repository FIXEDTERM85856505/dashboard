import { apiRequest } from './client'

export interface SuccessorPoolTalent {
  id: string
  successor_no: string
  display_name: string
  function_name: string | null
  org_unit: string | null
  grade: string | null
  readiness_level: 'READY_NOW' | 'READY_2_3_YEARS' | 'READY_3_PLUS_YEARS' | null
  cross_gb: boolean
  cross_function: boolean
  position_nomination: string | null
}

export interface ManagedTalent {
  id: string
  employee_ref: string | null
  display_name: string
  grade: string | null
  division: string | null
  function_name: string | null
  location: string | null
  performance: string | null
  tp_info: string | null
  tp_year: number | null
  current_position_since: string | null
  retirement_countdown: string | null
  tenure_count: string | null
  is_unstable: boolean | null
  key_to_retain: boolean | null
  is_active: boolean
  version: number
  talent_card_available: boolean
  nominations: Array<{
    position_id: string
    position_code: string
    position_name: string | null
    readiness: 'READY_NOW' | 'READY_2_3_YEARS' | 'READY_3_PLUS_YEARS'
    nomination_note: string | null
  }>
}

export interface ManagedTalentPage {
  items: ManagedTalent[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface ManagedTalentCreate {
  employee_ref: string
  display_name: string
  grade: string | null
  division: string | null
  function_name: string | null
  location: string | null
  performance: string | null
  tp_info: string | null
  tp_year: number | null
  current_position_since: string | null
  retirement_countdown: string | null
  tenure_count: string | null
  is_unstable: boolean | null
  key_to_retain: boolean | null
}

export interface ManagedTalentUpdate extends Omit<ManagedTalentCreate, 'employee_ref'> {
  version: number
}

const jsonHeaders = { 'Content-Type': 'application/json' }

export function getSuccessorPoolTalents(signal?: AbortSignal) {
  return apiRequest<SuccessorPoolTalent[]>("/talents/successor-pool", { signal })
}

export function getManagedTalents(
  q: string,
  page: number,
  pageSize: number,
  signal?: AbortSignal,
) {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  })
  const normalized = q.trim()
  if (normalized) {
    params.set('q', normalized)
  }
  return apiRequest<ManagedTalentPage>(`/talents?${params.toString()}`, { signal })
}

export function createManagedTalent(payload: ManagedTalentCreate) {
  return apiRequest<ManagedTalent>('/talents', {
    method: 'POST',
    headers: jsonHeaders,
    body: JSON.stringify(payload),
  })
}

export function updateManagedTalent(talentId: string, payload: ManagedTalentUpdate) {
  return apiRequest<ManagedTalent>(`/talents/${talentId}`, {
    method: 'PATCH',
    headers: jsonHeaders,
    body: JSON.stringify(payload),
  })
}

export function deleteManagedTalent(talentId: string, version: number) {
  return apiRequest<void>(`/talents/${talentId}`, {
    method: 'DELETE',
    headers: { 'If-Match': String(version) },
  })
}
