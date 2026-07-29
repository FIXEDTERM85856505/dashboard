import { vi } from 'vitest'
import type { CalibrationDetail } from '../api/calibration'

export const calibrationDetail: CalibrationDetail = {
  position: {
    id: 'position-1', position_code: 'AAA/POSITION-001', position_name: '示例岗位',
    position_level: 'L2', division: 'AAA', function_name: 'Engineering', location: 'CN',
    span_of_control: 6, version: 1,
  },
  talent: {
    id: 'talent-2', successor_no: 'S1', local_id: 'FIXTURE-LOCAL-ID', age: '42',
    position_nomination: '2027 ready for 示例岗位',
    readiness_recommendation: 'READY_NOW', display_name: '示例校准人才',
    org_unit: 'AAA/UNIT', grade: 'G7', division: 'AAA',
    function_name: 'Engineering', location: 'CN', performance: 'Strong', tp_info: 'TP2',
    tp_year: 2026, current_position_since: '2023-01-01', retirement_countdown: '10+ years',
    tenure_count: '3 years', is_unstable: false,
    key_to_retain: false, working_history: 'Imported fictional working history.',
    version: 1,
  },
  nominations: [{
    id: 'nomination-1', readiness: 'READY_NOW', nomination_note: null,
    cross_gb: false, status: 'DRAFT',
    version: 1,
  }],
  talent_nominations: [{
    id: 'nomination-1', position_id: 'position-1', position_code: 'AAA/POSITION-001',
    position_name: '示例岗位', division: 'AAA', function_name: 'Engineering', location: 'CN',
    readiness: 'READY_NOW', cross_gb: false, cross_function: false,
    position_mapping: 'Imported mapping', movement_year: '2026', version: 1,
  }],
  assessment: {
    version: 1,
    competency_leadership: '现有领导力评估', potential_willingness: null,
    mobility_check: null, cross_division: false, cross_function: false,
    international_experience: false, leadership_experience: true,
    project_experience: false, movement_notes: null, updated_by: null, updated_at: null,
  },
  checks: [
    { code: 'PERFORMANCE', label: 'Performance Check', status: 'MEET', severity: 'info', message: '已满足。', params: {} },
    { code: 'TENURE', label: 'Tenure Check', status: 'MEET', severity: 'info', message: '已满足。', params: {} },
  ],
  meeting_result: {
    id: null, calibration_year: 2027, meeting_status: 'DRAFT', version: 0,
    ready_now_result: null, ready_2_3_result: null, ready_3_5_result: null,
    development_action: null,
    readiness_tracking: [
      { readiness: 'READY_NOW', nomination_id: null, next_step_development: null, cross_gb: null, cross_function: null, position_mapping_id: null, position_mapping: null, movement_year: null, follow_up_action: null, responsible: null, tracking_time: null },
      { readiness: 'READY_2_3_YEARS', nomination_id: null, next_step_development: null, cross_gb: null, cross_function: null, position_mapping_id: null, position_mapping: null, movement_year: null, follow_up_action: null, responsible: null, tracking_time: null },
      { readiness: 'READY_3_PLUS_YEARS', nomination_id: null, next_step_development: null, cross_gb: null, cross_function: null, position_mapping_id: null, position_mapping: null, movement_year: null, follow_up_action: null, responsible: null, tracking_time: null },
    ],
    updated_by: null, updated_at: null,
  },
}

export function installCalibrationFetch(detail: CalibrationDetail = calibrationDetail) {
  let current = detail
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (!init?.method || init.method === 'GET') {
      return Promise.resolve({ ok: true, status: 200, json: async () => current })
    }
    const body = JSON.parse(String(init.body || '{}'))
    let payload
    if (url.includes('/assessment')) {
      payload = { ...current.assessment, ...body, version: body.version + 1 }
      current = { ...current, assessment: payload }
    } else if (url.endsWith('/submit')) {
      payload = {
        ...current.meeting_result,
        meeting_status: 'SUBMITTED',
        version: body.version + 1,
      }
      current = { ...current, meeting_result: payload }
    } else {
      payload = {
        ...current.meeting_result,
        ...body,
        version: body.version + 1,
        id: 'result-1',
      }
      current = { ...current, meeting_result: payload }
    }
    return Promise.resolve({ ok: true, status: 200, json: async () => payload })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}
