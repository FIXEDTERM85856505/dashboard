import { vi } from 'vitest'
import type { DashboardSummary, PositionPage } from '../api/dashboard'

export const dashboardSummary: DashboardSummary = {
  total_successors: 2,
  total_positions: 1,
  positions_with_two_successors: 1,
  positions_with_two_successors_percentage: 100,
  positions_with_ready_now_successor: 1,
  positions_with_ready_now_successor_percentage: 100,
  positions_with_cross_gb_successor: 1,
  positions_with_cross_gb_successor_percentage: 100,
}

export const positionPage: PositionPage = {
  items: [
    {
      id: 'position-1',
      position_code: 'AAA/POSITION-001',
      position_name: 'Alpha Engineering Lead',
      position_level: 'L1',
      division: 'AAA',
      function_name: 'Engineering',
      location: 'CN',
      incumbent_name: 'Mr. 示例现任甲',
      incumbent_talent_id: 'talent-incumbent-1',
      vacancy_risk: true,
      version: 1,
      nominations: {
        ready_now: [
          {
            id: 'nomination-1',
            talent_id: 'talent-1',
            display_name: '示例人才乙',
            source_type: 'DROPDOWN',
            manual_input: null,
            cross_gb: true,
            readiness: 'READY_NOW',
            nomination_note: null,
            sort_order: 1,
            version: 1,
          },
        ],
        ready_2_3_years: [],
        ready_3_plus_years: [],
      },
      reminders: [],
    },
  ],
  total: 1,
  page: 1,
  page_size: 25,
  total_pages: 1,
}

export function installDashboardFetch(page: PositionPage = positionPage) {
  const successorPoolTalents = [{
    id: 'talent-1',
    successor_no: 'S1',
    display_name: '示例人才乙',
    function_name: 'Engineering',
    org_unit: null,
    grade: null,
    readiness_level: 'READY_NOW',
    cross_gb: true,
    cross_function: true,
    position_nomination: 'Alpha Engineering Lead',
  }]
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const payload = url.includes('/talents/successor-pool')
      ? successorPoolTalents
      : init?.method === 'PATCH'
      ? { ...page.items[0], vacancy_risk: false, version: 2 }
      : url.includes('/dashboard/summary') ? dashboardSummary : page
    return Promise.resolve({
      ok: true,
      status: 200,
      json: async () => payload,
    })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}
