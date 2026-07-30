import { apiRequest } from './client'

export interface DashboardFilters {
  q: string
  positionLevel: string
  division: string
  functionName: string
  location: string
  divisionValues?: string[]
  functionValues?: string[]
  locationValues?: string[]
  vacancyRisk: '' | 'true' | 'false'
  readiness: '' | ReadinessLevel
  crossGb?: '' | 'true' | 'false'
  crossFunction?: '' | 'true' | 'false'
}

export interface DashboardSummary {
  total_successors: number
  total_positions: number
  positions_with_two_successors: number
  positions_with_two_successors_percentage: number
  positions_with_ready_now_successor: number
  positions_with_ready_now_successor_percentage: number
  positions_with_cross_gb_successor: number
  positions_with_cross_gb_successor_percentage: number
}

export interface NominationSummary {
  id: string
  talent_id: string | null
  display_name: string | null
  source_type: 'DROPDOWN' | 'MANUAL'
  manual_input: string | null
  cross_gb: boolean
  readiness: ReadinessLevel
  nomination_note: string | null
  sort_order: number
  version: number
}

export type ReadinessLevel =
  | 'READY_NOW'
  | 'READY_2_3_YEARS'
  | 'READY_3_PLUS_YEARS'

export interface ReadinessGroups {
  ready_now: NominationSummary[]
  ready_2_3_years: NominationSummary[]
  ready_3_plus_years: NominationSummary[]
}

export interface PositionListItem {
  id: string
  position_code: string
  position_name: string | null
  position_level: string | null
  division: string
  function_name: string | null
  location: string | null
  incumbent_talent_id: string | null
  incumbent_name: string | null
  vacancy_risk: boolean
  version: number
  nominations: ReadinessGroups
  reminders: RuleResult[]
}

export interface RuleResult {
  code: string
  label: string
  status: 'MEET' | 'NOT_MEET' | 'WARNING' | 'NOT_AVAILABLE'
  severity: 'info' | 'warning' | 'error'
  message: string
  params: Record<string, unknown>
}

export interface PositionPage {
  items: PositionListItem[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

function buildFilterParams(filters: DashboardFilters) {
  const params = new URLSearchParams()
  const values: Array<[string, string]> = [
    ['q', filters.q],
    ['position_level', filters.positionLevel],
    ['vacancy_risk', filters.vacancyRisk],
    ['readiness', filters.readiness],
    ['cross_gb', filters.crossGb ?? ''],
    ['cross_function', filters.crossFunction ?? ''],
  ]

  for (const [key, value] of values) {
    const normalized = value.trim()
    if (normalized) {
      params.set(key, normalized)
    }
  }

  const multiValueFilters: Array<[string, string[]]> = [
    ['division', filters.divisionValues ?? (filters.division ? [filters.division] : [])],
    ['function_name', filters.functionValues ?? (filters.functionName ? [filters.functionName] : [])],
    ['location', filters.locationValues ?? (filters.location ? [filters.location] : [])],
  ]
  for (const [key, selectedValues] of multiValueFilters) {
    for (const value of selectedValues) {
      const normalized = value.trim()
      if (normalized) {
        params.append(key, normalized)
      }
    }
  }

  return params
}

export function getDashboardSummary(filters: DashboardFilters, signal?: AbortSignal) {
  const params = buildFilterParams(filters)
  const query = params.size ? `?${params.toString()}` : ''
  return apiRequest<DashboardSummary>(`/dashboard/summary${query}`, { signal })
}

export function getPositions(
  filters: DashboardFilters,
  page: number,
  pageSize: number,
  signal?: AbortSignal,
) {
  const params = buildFilterParams(filters)
  params.set('page', String(page))
  params.set('page_size', String(pageSize))
  return apiRequest<PositionPage>(`/positions?${params.toString()}`, { signal })
}

export function updatePositionFlag(
  positionId: string,
  vacancyRisk: boolean,
  version: number,
) {
  return apiRequest<PositionListItem>(`/positions/${positionId}/flag`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ vacancy_risk: vacancyRisk, version }),
  })
}
