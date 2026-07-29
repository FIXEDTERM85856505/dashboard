import { apiRequest } from './client'
import type { ReadinessLevel, RuleResult } from './dashboard'

export interface AssessmentData {
  version: number
  competency_leadership: string | null
  potential_willingness: string | null
  mobility_check: string | null
  cross_division: boolean | null
  cross_function: boolean | null
  international_experience: boolean | null
  leadership_experience: boolean | null
  project_experience: boolean | null
  movement_notes: string | null
}

export interface AssessmentRead extends AssessmentData {
  updated_by: string | null
  updated_at: string | null
}

export type MovementYear = '2026' | '2027' | '2028' | '2029' | '2030' | '2030_ONWARD'

export interface CalibrationReadinessTrackingData {
  readiness: ReadinessLevel
  nomination_id: string | null
  next_step_development: string | null
  cross_gb: boolean | null
  cross_function: boolean | null
  position_mapping_id: string | null
  position_mapping: string | null
  movement_year: MovementYear | null
  follow_up_action: string | null
  responsible: string | null
  tracking_time: string | null
}

export interface CalibrationDraftData {
  version: number
  ready_now_result: string | null
  ready_2_3_result: string | null
  ready_3_5_result: string | null
  development_action: string | null
  readiness_tracking?: CalibrationReadinessTrackingData[]
}

export interface CalibrationDraftRead extends CalibrationDraftData {
  id: string | null
  calibration_year: number
  meeting_status: string
  version: number
  updated_by: string | null
  updated_at: string | null
}

export interface CalibrationDetail {
  position: {
    id: string
    position_code: string
    position_name: string | null
    position_level: string | null
    division: string
    function_name: string | null
    location: string | null
    span_of_control: number | null
    version: number
  }
  talent: {
    id: string
    successor_no?: string | null
    local_id?: string | null
    age?: string | null
    position_nomination?: string | null
    readiness_recommendation?: ReadinessLevel | null
    display_name: string
    org_unit?: string | null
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
    performance_check?: boolean | null
    tenure_check?: boolean | null
    retirement_check?: boolean | null
    career_element_check?: boolean | null
    working_history?: string | null
    version: number
  }
  nominations: Array<{
    id: string
    readiness: ReadinessLevel
    nomination_note: string | null
    cross_gb: boolean
    status: string
    version: number
  }>
  talent_nominations: Array<{
    id: string
    position_id: string
    position_code: string
    position_name: string | null
    division: string
    function_name: string | null
    location: string | null
    readiness: ReadinessLevel
    cross_gb: boolean
    cross_function: boolean
    position_mapping?: string | null
    movement_year?: MovementYear | null
    version: number
  }>
  assessment: AssessmentRead
  checks: RuleResult[]
  meeting_result: CalibrationDraftRead
}

export interface TalentCardTalentUpdate {
  version: number
  display_name: string
  org_unit: string | null
  grade: string | null
  division: string | null
  function_name: string | null
  location: string | null
  current_position_since: string | null
  tenure_count: string | null
  key_to_retain: boolean | null
}

export interface TalentCardPositionUpdate {
  version: number
  position_name: string | null
  position_level: string | null
  division: string
  function_name: string | null
  location: string | null
  span_of_control: number | null
}

export interface TalentCardUpdate {
  talent: TalentCardTalentUpdate
  position: TalentCardPositionUpdate
  assessment: AssessmentData
  meeting_result: CalibrationDraftData
}

const jsonHeaders = { 'Content-Type': 'application/json' }

export function getCalibrationDetail(
  positionId: string,
  talentId: string,
  year: number,
  signal?: AbortSignal,
) {
  return apiRequest<CalibrationDetail>(
    `/positions/${positionId}/talents/${talentId}/calibration?year=${year}`,
    { signal },
  )
}

export function getTalentCard(
  positionId: string,
  talentId: string,
  year: number,
  signal?: AbortSignal,
) {
  return apiRequest<CalibrationDetail>(
    `/positions/${positionId}/talents/${talentId}/talent-card?year=${year}`,
    { signal },
  )
}

export function getSuccessorPoolTalentCard(
  talentId: string,
  year: number,
  signal?: AbortSignal,
) {
  return apiRequest<CalibrationDetail>(
    `/talents/${talentId}/successor-pool-card?year=${year}`,
    { signal },
  )
}

export function saveTalentCard(
  positionId: string,
  talentId: string,
  year: number,
  payload: TalentCardUpdate,
) {
  return apiRequest<CalibrationDetail>(
    `/positions/${positionId}/talents/${talentId}/talent-card/${year}`,
    {
      method: 'PUT',
      headers: jsonHeaders,
      body: JSON.stringify(payload),
    },
  )
}

export function saveSuccessorPoolTalentCard(
  talentId: string,
  year: number,
  payload: TalentCardUpdate,
) {
  return apiRequest<CalibrationDetail>(
    `/talents/${talentId}/successor-pool-card/${year}`,
    {
      method: 'PUT',
      headers: jsonHeaders,
      body: JSON.stringify(payload),
    },
  )
}

export function saveAssessment(talentId: string, payload: AssessmentData) {
  return apiRequest<AssessmentRead>(`/talents/${talentId}/assessment`, {
    method: 'PATCH',
    headers: jsonHeaders,
    body: JSON.stringify(payload),
  })
}

export function saveCalibrationDraft(
  positionId: string,
  talentId: string,
  year: number,
  payload: CalibrationDraftData,
) {
  return apiRequest<CalibrationDraftRead>(
    `/positions/${positionId}/talents/${talentId}/calibration/${year}`,
    {
      method: 'PUT',
      headers: jsonHeaders,
      body: JSON.stringify(payload),
    },
  )
}

export function submitCalibration(
  positionId: string,
  talentId: string,
  year: number,
  version: number,
) {
  return apiRequest<CalibrationDraftRead>(
    `/positions/${positionId}/talents/${talentId}/calibration/${year}/submit`,
    {
      method: 'POST',
      headers: jsonHeaders,
      body: JSON.stringify({ version }),
    },
  )
}
