import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import type { CalibrationDetail } from '../api/calibration'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthContext, stateFor } from '../auth/authState'
import { calibrationDetail } from '../test/calibrationFixtures'
import { TalentCardDrawer } from './TalentCardDrawer'

function installTalentCardFetch(detail: CalibrationDetail = calibrationDetail) {
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    void init
    const url = String(input)
    if (url.includes('/positions?')) {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => ({
          items: [calibrationDetail.position],
          total: 1, page: 1, page_size: 100, total_pages: 1,
        }),
      })
    }
    if (url.includes('/talent-card')) {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => detail,
      })
    }
    return Promise.resolve({ ok: true, status: 200, json: async () => ({}) })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function renderDrawer(
  readOnly = false,
  presentation: 'drawer' | 'page' = 'drawer',
) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const auth = stateFor({
    id: 'user-1',
    display_name: '虚构用户',
    email: null,
    roles: readOnly ? ['VIEWER'] : ['CALIBRATION_EDITOR'],
    position_ids: ['position-1'],
    all_positions: false,
    development_identity: false,
  })
  const pagePresentation = presentation === 'page'
  const initialPath = pagePresentation
    ? '/talent-review/positions/position-1/talents/talent-2/talent-card?year=2027'
    : '/positions/position-1/talents/talent-2/talent-card?year=2027'
  const routePath = pagePresentation
    ? '/talent-review/positions/:positionId/talents/:talentId/talent-card'
    : '/positions/:positionId/talents/:talentId/talent-card'
  const result = render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={auth}>
        <MemoryRouter initialEntries={[initialPath]}>
          <Routes>
            <Route path="/" element={<p>Dashboard restored</p>} />
            <Route path="/talent-review" element={<p>Talent Card restored</p>} />
            <Route
              path={routePath}
              element={
                <TalentCardDrawer
                  presentation={presentation}
                  closeTo={pagePresentation ? '/talent-review' : '/'}
                />
              }
            />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
  return { client, ...result }
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('Talent Card drawer', () => {
  it('编辑者可以按精简资料布局保存人员、评估和会议结果', async () => {
    const fetchMock = installTalentCardFetch()
    const { client } = renderDrawer()
    const invalidateSpy = vi.spyOn(client, 'invalidateQueries')

    const name = await screen.findByLabelText('Name')
    expect(screen.getByRole('region', { name: 'Position nomination' })).toHaveTextContent(
      'Position Nomination2027 ready for 示例岗位DivisionAAAFunctionEngineeringS1',
    )
    expect(screen.getByLabelText('Nomination sequence')).toHaveTextContent('S1')
    expect(screen.getByText('Imported fictional working history.')).toBeInTheDocument()
    expect(screen.getByText('示例校准人才 · 示例岗位')).toBeInTheDocument()
    expect(screen.queryByLabelText('Gender title')).not.toBeInTheDocument()
    expect(screen.queryByRole('img', { name: /Profile avatar placeholder/ })).not.toBeInTheDocument()
    expect(screen.queryByText('Organizational Information')).not.toBeInTheDocument()
    expect(screen.queryByText('Position Information')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Talent Card', level: 2 })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Working History' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'SPL Comment' })).toBeInTheDocument()
    expect(screen.getByLabelText('Competency & Leadership')).toHaveAttribute('rows', '1')
    expect(screen.getByLabelText('Potential & Willingness')).toHaveAttribute('rows', '1')
    expect(screen.getByLabelText('Career Element Notes')).toHaveAttribute('rows', '1')
    fireEvent.change(name, { target: { value: 'Ms. 虚构修改人员' } })
    expect(name).toHaveValue('Ms. 虚构修改人员')
    fireEvent.change(screen.getByLabelText('Org Unit'), { target: { value: 'VM' } })
    fireEvent.change(screen.getByLabelText('Salary Grade'), { target: { value: 'G8' } })
    fireEvent.change(screen.getByLabelText('Working Location'), { target: { value: 'Suzhou' } })
    fireEvent.change(screen.getByLabelText('Position Since'), { target: { value: '2024-02-01' } })
    fireEvent.change(screen.getByLabelText('Competency & Leadership'), { target: { value: '虚构更新评估' } })
    const trackingPanel = screen.getByRole('heading', { name: 'Succession readiness tracking' }).closest('section')
    expect(trackingPanel).not.toBeNull()
    expect(within(trackingPanel as HTMLElement).getAllByRole('columnheader')).toHaveLength(10)
    expect(screen.getByRole('rowheader', { name: 'Ready-Now' })).toBeInTheDocument()
    expect(screen.getByRole('rowheader', { name: '2–3 yrs ready' })).toBeInTheDocument()
    expect(screen.getByRole('rowheader', { name: '3yrs+ ready' })).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Ready-Now next step development'), { target: { value: 'Prepare for target role' } })
    const crossGb = screen.getByRole('checkbox', { name: 'Ready-Now Cross-GB' })
    const crossFunction = screen.getByRole('checkbox', { name: 'Ready-Now Cross-function' })
    expect(crossGb).not.toBeChecked()
    expect(crossFunction).not.toBeChecked()
    fireEvent.change(screen.getByLabelText('Ready-Now position mapping'), { target: { value: 'Target role mapping' } })
    fireEvent.change(screen.getByLabelText('Ready-Now year of movement'), { target: { value: '2028' } })
    fireEvent.change(screen.getByLabelText('Ready-Now follow up action'), { target: { value: 'Quarterly review' } })
    fireEvent.change(screen.getByLabelText('Ready-Now responsible'), { target: { value: 'Example owner' } })
    fireEvent.change(screen.getByLabelText('Ready-Now tracking time'), { target: { value: '2028-Q1' } })
    expect(screen.queryByText('DRAFT · 2027')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input, init]) =>
        String(input).endsWith('/talent-card/2027') && init?.method === 'PUT',
      )).toBe(true)
    })
    const saveCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'PUT')
    const payload = JSON.parse(String(saveCall?.[1]?.body))
    expect(payload).toMatchObject({
      talent: {
        version: 1,
        display_name: 'Ms. 虚构修改人员',
        org_unit: 'VM',
        division: 'AAA',
        grade: 'G8',
        location: 'Suzhou',
        current_position_since: '2024-02-01',
      },
      position: {
        version: 1,
        position_name: '示例岗位',
        position_level: 'L2',
        division: 'AAA',
        function_name: 'Engineering',
        location: 'CN',
      },
      assessment: { version: 1, competency_leadership: '虚构更新评估' },
      meeting_result: {
        version: 0,
        ready_now_result: null,
        readiness_tracking: expect.arrayContaining([
          {
            readiness: 'READY_NOW',
            nomination_id: 'nomination-1',
            next_step_development: 'Prepare for target role',
            cross_gb: null,
            cross_function: null,
            position_mapping_id: null,
            position_mapping: 'Target role mapping',
            movement_year: '2028',
            follow_up_action: 'Quarterly review',
            responsible: 'Example owner',
            tracking_time: '2028-Q1',
          },
        ]),
      },
    })
    expect(JSON.stringify(payload)).not.toContain('employee_ref')
    await waitFor(() => {
      expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['managed-talents'] })
      expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['talent-review-cards'] })
    })
  })

  it('independently saves Cross-GB in Talent Card tracking data', async () => {
    const fetchMock = installTalentCardFetch()
    renderDrawer()

    fireEvent.click(await screen.findByRole('checkbox', { name: 'Ready-Now Cross-GB' }))
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input, init]) =>
        String(input).endsWith('/talent-card/2027') && init?.method === 'PUT',
      )).toBe(true)
    })
    const saveCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'PUT')
    const rows = JSON.parse(String(saveCall?.[1]?.body)).meeting_result.readiness_tracking
    expect(rows).toEqual(expect.arrayContaining([
      expect.objectContaining({
        readiness: 'READY_NOW',
        nomination_id: 'nomination-1',
        cross_gb: true,
      }),
    ]))
    expect(fetchMock.mock.calls.some(([input, init]) =>
      String(input).includes('/nominations/') && init?.method === 'PATCH',
    )).toBe(false)
  })

  it('Career Elements 变更需要确认，取消时保持原值', async () => {
    const fetchMock = installTalentCardFetch()
    const confirmMock = vi
      .spyOn(window, 'confirm')
      .mockReturnValueOnce(false)
      .mockReturnValueOnce(true)
    renderDrawer()

    const careerElement = await screen.findByLabelText('Cross-Division')
    expect(careerElement).not.toBeChecked()

    fireEvent.click(careerElement)
    expect(confirmMock).toHaveBeenNthCalledWith(
      1,
      expect.stringContaining('Confirm that you want to enable “Cross-Division”'),
    )
    expect(careerElement).not.toBeChecked()
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'PUT')).toBe(false)

    fireEvent.click(careerElement)
    expect(careerElement).toBeChecked()
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'PUT')).toBe(true)
    })
    const saveCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'PUT')
    expect(JSON.parse(String(saveCall?.[1]?.body))).toMatchObject({
      assessment: { cross_division: true },
    })
    confirmMock.mockRestore()
  })

  it('可新增、调整和移除人才的岗位提名，并从同一份提名数据刷新卡片', async () => {
    let detail = structuredClone(calibrationDetail)
    const positions = [
      {
        id: 'position-1', position_code: 'AAA/POSITION-001', position_name: '示例岗位',
        position_level: 'L2', division: 'AAA', function_name: 'Engineering', location: 'CN',
        incumbent_talent_id: null, incumbent_name: null, vacancy_risk: false,
        nominations: { ready_now: [], ready_2_3_years: [], ready_3_plus_years: [] }, reminders: [],
      },
      {
        id: 'position-2', position_code: 'BBB/POSITION-002', position_name: '目标岗位',
        position_level: 'L3', division: 'BBB', function_name: 'Operations', location: 'DE',
        incumbent_talent_id: null, incumbent_name: null, vacancy_risk: false,
        nominations: { ready_now: [], ready_2_3_years: [], ready_3_plus_years: [] }, reminders: [],
      },
    ]
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || 'GET'
      if (url.includes('/positions?')) {
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: positions, total: 2, page: 1, page_size: 100, total_pages: 1 }) })
      }
      if (url.includes('/talent-card') && method === 'GET') {
        return Promise.resolve({ ok: true, status: 200, json: async () => detail })
      }
      if (url.endsWith('/positions/position-2/nominations') && method === 'POST') {
        const nomination = {
          id: 'nomination-2', position_id: 'position-2', position_code: 'BBB/POSITION-002',
          position_name: '目标岗位', division: 'BBB', function_name: 'Operations', location: 'DE',
          readiness: 'READY_2_3_YEARS' as const, cross_gb: false, cross_function: false, version: 1,
        }
        detail = { ...detail, talent_nominations: [...detail.talent_nominations, nomination] }
        return Promise.resolve({ ok: true, status: 201, json: async () => nomination })
      }
      if (url.endsWith('/nominations/nomination-2') && method === 'PATCH') {
        const body = JSON.parse(String(init?.body || '{}'))
        detail = {
          ...detail,
          talent_nominations: detail.talent_nominations.map((item) => item.id === 'nomination-2'
            ? { ...item, readiness: body.readiness || item.readiness, position_id: body.position_id || item.position_id, version: 2 }
            : item),
        }
        return Promise.resolve({ ok: true, status: 200, json: async () => ({}) })
      }
      if (url.endsWith('/nominations/nomination-2') && method === 'DELETE') {
        detail = { ...detail, talent_nominations: detail.talent_nominations.filter((item) => item.id !== 'nomination-2') }
        return Promise.resolve({ ok: true, status: 204, json: async () => null })
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({}) })
    })
    vi.stubGlobal('fetch', fetchMock)
    const confirmMock = vi.spyOn(window, 'confirm').mockReturnValue(true)
    renderDrawer()

    const addPosition = await screen.findByLabelText('Add successor position for 2–3 yrs ready')
    await waitFor(() => {
      expect(document.querySelector('datalist option[value="目标岗位"]')).not.toBeNull()
    })
    fireEvent.change(addPosition, { target: { value: '目标岗位' } })
    fireEvent.blur(addPosition)

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([input, init]) =>
        String(input).endsWith('/positions/position-2/nominations') && init?.method === 'POST',
      )
      expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
        talent_id: 'talent-2', readiness: 'READY_2_3_YEARS', source_type: 'DROPDOWN',
      })
    })
    expect(screen.queryByLabelText('Move BBB/POSITION-002 to readiness')).not.toBeInTheDocument()
    expect(await screen.findByLabelText('2–3 yrs ready successor position 目标岗位')).toHaveValue('目标岗位')
    fireEvent.click(await screen.findByRole('button', { name: /Remove 目标岗位/ }))
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input, init]) =>
        String(input).endsWith('/nominations/nomination-2') && init?.method === 'DELETE',
      )).toBe(true)
    })
    confirmMock.mockRestore()
  })

  it('同一 Readiness 的多个岗位分别显示并保存独立跟踪字段', async () => {
    const detail = structuredClone(calibrationDetail)
    detail.talent_nominations.push({
      id: 'nomination-2',
      position_id: 'position-2',
      position_code: 'BBB/POSITION-002',
      position_name: '第二岗位',
      division: 'BBB',
      function_name: 'Operations',
      location: 'DE',
      readiness: 'READY_NOW',
      cross_gb: true,
      cross_function: false,
      version: 1,
    })
    detail.meeting_result.readiness_tracking = [
      {
        readiness: 'READY_NOW', nomination_id: 'nomination-1',
        next_step_development: 'First development', cross_gb: null, cross_function: null,
        position_mapping_id: null, position_mapping: 'First mapping', movement_year: '2027',
        follow_up_action: 'First follow up', responsible: 'First owner', tracking_time: '2027-Q1',
      },
      {
        readiness: 'READY_NOW', nomination_id: 'nomination-2',
        next_step_development: 'Second development', cross_gb: true, cross_function: null,
        position_mapping_id: null, position_mapping: 'Second mapping', movement_year: '2028',
        follow_up_action: 'Second follow up', responsible: 'Second owner', tracking_time: '2028-Q1',
      },
    ]
    const fetchMock = installTalentCardFetch()
    fetchMock.mockImplementation((input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/positions?')) {
        return Promise.resolve({
          ok: true, status: 200,
          json: async () => ({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => detail })
    })
    renderDrawer()

    expect(await screen.findByLabelText('Ready-Now next step development for 示例岗位')).toHaveValue('First development')
    expect(screen.getByLabelText('Ready-Now next step development for 第二岗位')).toHaveValue('Second development')
    expect(screen.getByRole('checkbox', { name: 'Ready-Now Cross-GB for 示例岗位' })).not.toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Ready-Now Cross-GB for 第二岗位' })).toBeChecked()
    fireEvent.change(screen.getByLabelText('Ready-Now position mapping for 示例岗位'), {
      target: { value: 'Updated first mapping' },
    })
    fireEvent.change(screen.getByLabelText('Ready-Now responsible for 第二岗位'), {
      target: { value: 'Updated second owner' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'PUT')).toBe(true)
    })
    const saveCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'PUT')
    const rows = JSON.parse(String(saveCall?.[1]?.body)).meeting_result.readiness_tracking
    expect(rows).toEqual(expect.arrayContaining([
      expect.objectContaining({
        nomination_id: 'nomination-1',
        position_mapping: 'Updated first mapping',
        responsible: 'First owner',
      }),
      expect.objectContaining({
        nomination_id: 'nomination-2',
        position_mapping: 'Second mapping',
        responsible: 'Updated second owner',
      }),
    ]))
  })

  it('Viewer 只能查看，不会获得保存或修改控件', async () => {
    installTalentCardFetch()
    renderDrawer(true)

    expect(await screen.findByLabelText('Name')).toBeDisabled()
    expect(screen.queryByLabelText('Gender title')).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Work history' })).not.toBeInTheDocument()
    expect(screen.getByText('Imported fictional working history.')).toBeInTheDocument()
    const checks = screen.getByRole('complementary', { name: 'Talent Readiness Check' })
    const checkTable = within(checks).getByRole('table', { name: 'Talent readiness check results' })
    expect(within(checkTable).getAllByRole('columnheader').map((node) => node.textContent)).toEqual([
      'Performance checklatest performance >= ++',
      'Tenure checkcurrent position >2 yrs',
      'Retirement checkRetirement yrs >5',
      'TP Info',
      'TP2 Career Element',
      'Recommend for...',
    ])
    expect(within(checkTable).getAllByRole('cell').map((node) => node.textContent)).toEqual([
      'Meet',
      'Meet',
      'Not Meet',
      'TP2',
      'Not Meet',
      'Ready-Now',
    ])
    expect(screen.queryByRole('img', { name: /Profile avatar placeholder/ })).not.toBeInTheDocument()
    expect(screen.queryByText('Mobility Check')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Competency & Leadership')).toBeDisabled()
    expect(screen.getByLabelText('Ready-Now next step development')).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Save changes' })).toBeDisabled()
    expect(screen.getByText('Your current role has read-only access.')).toBeInTheDocument()
  })

  it('Successor Pool 的 Performance Check 和 TP Info 保持 Excel 的 N/A', async () => {
    installTalentCardFetch({
      ...calibrationDetail,
      talent: {
        ...calibrationDetail.talent,
        tp_info: 'N/A',
      },
      checks: calibrationDetail.checks.map((check) => (
        check.code === 'PERFORMANCE'
          ? { ...check, status: 'NOT_AVAILABLE', severity: 'warning' }
          : check
      )),
    })
    renderDrawer(true)

    const checks = await screen.findByRole('complementary', {
      name: 'Talent Readiness Check',
    })
    const checkTable = within(checks).getByRole('table', {
      name: 'Talent readiness check results',
    })
    const values = within(checkTable).getAllByRole('cell')

    expect(values[0]).toHaveTextContent('N/A')
    expect(values[3]).toHaveTextContent('N/A')
  })

  it('全页呈现没有 dialog，并可返回人员选择', async () => {
    installTalentCardFetch()
    renderDrawer(false, 'page')

    expect(await screen.findByRole('heading', { name: 'Talent Card', level: 2 })).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(document.querySelector('[data-layout="page"]')).not.toBeNull()

    fireEvent.click(screen.getAllByRole('button', { name: 'Back to Talent Pool' })[0])

    expect(await screen.findByText('Talent Card restored')).toBeInTheDocument()
  })

  it('关闭按钮可从直达链接返回 Dashboard', async () => {
    installTalentCardFetch()
    renderDrawer()

    await screen.findByLabelText('Name')
    fireEvent.click(screen.getByRole('button', { name: 'Close Talent Card' }))

    expect(await screen.findByText('Dashboard restored')).toBeInTheDocument()
  })
})
