import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from './App'
import { dashboardSummary, installDashboardFetch, positionPage } from './test/dashboardFixtures'
import { calibrationDetail, installCalibrationFetch } from './test/calibrationFixtures'


function installAppFetch() {
  let detail = calibrationDetail
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (url.includes('/talent-card') || url.includes('/successor-pool-card')) {
      if (init?.method === 'PUT') {
        const payload = JSON.parse(String(init.body))
        detail = {
          ...detail,
          talent: { ...detail.talent, ...payload.talent, version: payload.talent.version + 1 },
          position: { ...detail.position, ...payload.position, version: payload.position.version + 1 },
          assessment: { ...detail.assessment, ...payload.assessment, version: payload.assessment.version + 1 },
          meeting_result: {
            ...detail.meeting_result,
            ...payload.meeting_result,
            id: 'result-1',
            version: payload.meeting_result.version + 1,
          },
        }
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => detail })
    }
    if (url.includes('/import/excel/preview')) {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => ({
          preview_token: 'preview-token',
          file_sha256: 'fixture-hash',
          add_count: 0,
          update_count: 1,
          conflict_count: 0,
          error_count: 0,
        }),
      })
    }
    if (url.includes('/import/excel/commit')) {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => ({ status: 'COMMITTED', add_count: 0, update_count: 1, row_count: 1 }),
      })
    }
    if (url.includes('/talents/successor-pool')) {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => [
          {
            id: 'talent-2',
            successor_no: 'S1',
            display_name: '示例校准人才',
            readiness_level: 'READY_NOW',
            cross_gb: true,
            cross_function: false,
          },
          {
            id: 'talent-3',
            successor_no: 'S2',
            display_name: '第二示例人才',
            readiness_level: 'READY_2_3_YEARS',
            cross_gb: false,
            cross_function: true,
          },
        ],
      })
    }
    if (url.includes('/successor-pool-card')) {
      return Promise.resolve({ ok: true, status: 200, json: async () => detail })
    }
    if (url.includes('/dashboard/summary')) {
      return Promise.resolve({ ok: true, status: 200, json: async () => dashboardSummary })
    }
    return Promise.resolve({ ok: true, status: 200, json: async () => positionPage })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function renderRoute(route: string) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })

  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  window.sessionStorage.clear()
  vi.unstubAllGlobals()
})

describe('应用路由', () => {
  it('渲染 Dashboard 和岗位数据', async () => {
    installDashboardFetch()

    renderRoute('/')

    expect(screen.getByRole('link', { name: 'BSCC Successor Planing Dashboard home' })).toBeInTheDocument()
    expect(await screen.findByText('Alpha Engineering Lead')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Back to Position Dashboard' })).not.toBeInTheDocument()
    expect(screen.queryByText('Reports')).not.toBeInTheDocument()
  })

  it('渲染岗位人才校准详情上下文', async () => {
    installCalibrationFetch()
    renderRoute('/positions/position-1/talents/talent-2/calibration?year=2027')

    expect(await screen.findByRole('heading', { name: 'Talent Card' })).toBeInTheDocument()
    expect(screen.getByText('示例校准人才')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Calibration Meeting Result' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to Position Dashboard' })).toHaveAttribute(
      'href',
      '/',
    )
  })

  it('通过独立路由在 Dashboard 之上渲染可编辑 Talent Card', async () => {
    const fetchMock = installAppFetch()
    renderRoute('/positions/position-1/talents/talent-2/talent-card?year=2027')

    expect(
      await screen.findByRole('heading', { name: 'Talent Card' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('dialog', { name: 'Talent Card' })).toBeInTheDocument()
    expect(await screen.findByLabelText('Competency & Leadership')).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Save changes' })).toBeDisabled()
    expect(screen.getByRole('link', { name: 'BSCC Successor Planing Dashboard home' })).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: '更新后的在岗人' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input, init]) =>
        String(input).includes('/talent-card/2027') && init?.method === 'PUT',
      )).toBe(true)
    })
    expect(await screen.findByText('Saved; Dashboard and Administration data refreshed.')).toBeInTheDocument()
  })

  it('点击 Dashboard 在岗人员会打开 Talent Card', async () => {
    installAppFetch()
    renderRoute('/')

    fireEvent.click(await screen.findByRole('link', { name: 'Mr. 示例现任甲' }))

    expect(
      await screen.findByRole('dialog', { name: 'Talent Card' }),
    ).toBeInTheDocument()
    expect(await screen.findByLabelText('Name')).toBeEnabled()
  })

  it('Talent Card 通过下拉选择并在 Talent Pool 页面内打开可编辑的半屏 Talent Card', async () => {
    const invalidateSpy = vi.spyOn(QueryClient.prototype, 'invalidateQueries')
    const fetchMock = installAppFetch()
    renderRoute('/')

    fireEvent.click(screen.getByRole('link', { name: 'Talent Card' }))
    expect(await screen.findByRole('heading', { name: 'Talent Card' })).toBeInTheDocument()

    const talentSelector = await screen.findByRole('combobox', { name: 'Select Talent Card' })
    fireEvent.focus(talentSelector)
    fireEvent.click(await screen.findByRole('option', { name: /示例校准人才/ }))
    fireEvent.click(screen.getByRole('button', { name: 'View Talent Card' }))

    expect(screen.getByRole('dialog', { name: 'Talent Card' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Expand Talent Card to full screen' })).toBeEnabled()
    expect(await screen.findByText('FIXTURE-LOCAL-ID')).toBeInTheDocument()
    expect(await screen.findByText('42')).toBeInTheDocument()
    expect(screen.getByLabelText('Working Location')).toHaveValue('CN')
    expect(screen.getByRole('complementary', { name: 'Main navigation' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Talent Card' }).className).toContain(
      'activeNavItem',
    )
    const nextStep = screen.getByLabelText('2–3 yrs ready next step development')
    const crossGb = screen.getByRole('checkbox', { name: '2–3 yrs ready Cross-GB' })
    const crossFunction = screen.getByRole('checkbox', { name: '2–3 yrs ready Cross-function' })
    const positionMapping = screen.getByLabelText('2–3 yrs ready position mapping')
    const movementYear = screen.getByLabelText('2–3 yrs ready year of movement')
    const followUp = screen.getByLabelText('2–3 yrs ready follow up action')
    const responsible = screen.getByLabelText('2–3 yrs ready responsible')
    const trackingTime = screen.getByLabelText('2–3 yrs ready tracking time')

    expect(nextStep).toHaveValue('')
    expect(positionMapping).toHaveValue('')
    expect(movementYear).toHaveValue('')
    expect(followUp).toHaveValue('')
    expect(responsible).toHaveValue('')
    expect(trackingTime).toHaveValue('')
    fireEvent.change(nextStep, { target: { value: 'Independent development' } })
    fireEvent.click(crossGb)
    fireEvent.click(crossFunction)
    fireEvent.change(positionMapping, { target: { value: 'Independent mapping' } })
    fireEvent.change(movementYear, { target: { value: '2029' } })
    fireEvent.change(followUp, { target: { value: 'Independent follow-up' } })
    fireEvent.change(responsible, { target: { value: 'Example owner' } })
    fireEvent.change(trackingTime, { target: { value: '2029-Q2' } })
    fireEvent.change(await screen.findByLabelText('Name'), { target: { value: '已更新的示例人才' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input, init]) =>
        String(input).includes('/successor-pool-card/2027') && init?.method === 'PUT',
      )).toBe(true)
    })
    const saveCall = fetchMock.mock.calls.find(([input, init]) =>
      String(input).includes('/successor-pool-card/2027') && init?.method === 'PUT',
    )
    const payload = JSON.parse(String(saveCall?.[1]?.body))
    expect(payload.meeting_result.readiness_tracking).toEqual(expect.arrayContaining([
      expect.objectContaining({
        readiness: 'READY_2_3_YEARS',
        nomination_id: null,
        next_step_development: 'Independent development',
        cross_gb: true,
        cross_function: true,
        position_mapping_id: null,
        position_mapping: 'Independent mapping',
        movement_year: '2029',
        follow_up_action: 'Independent follow-up',
        responsible: 'Example owner',
        tracking_time: '2029-Q2',
      }),
    ]))
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['successor-pool-talents'] })
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['successor-pool-review-talents'] })

    fireEvent.click(screen.getByRole('button', { name: 'Close Talent Card' }))
    const restoredSelector = await screen.findByRole('combobox', { name: 'Select Talent Card' })
    expect(restoredSelector).toHaveValue('示例校准人才 · S1 · Unnamed position')
    expect(screen.getByRole('button', { name: 'View Talent Card' })).toBeEnabled()
    fireEvent.click(screen.getByRole('button', { name: 'View Talent Card' }))
    expect(
      await screen.findByLabelText('2–3 yrs ready next step development'),
    ).toHaveValue('Independent development')
    expect(screen.getByLabelText('2–3 yrs ready responsible')).toHaveValue('Example owner')
    expect(screen.getByLabelText('2–3 yrs ready tracking time')).toHaveValue('2029-Q2')
  })

  it("从 Talent Pool 返回 Dashboard 时保持页面可用", async () => {
    installAppFetch()
    renderRoute("/")

    fireEvent.click(screen.getByRole("link", { name: "Talent Pool" }))
    expect(await screen.findByRole("heading", { name: "Talent Pool" })).toBeInTheDocument()

    const talentSelector = await screen.findByRole("combobox", { name: "Select Talent Card" })
    fireEvent.focus(talentSelector)
    expect(await screen.findByRole("option", { name: /示例校准人才/ })).toBeInTheDocument()

    fireEvent.click(screen.getByRole("link", { name: "Position Dashboard" }))
    expect(await screen.findByText("Alpha Engineering Lead")).toBeInTheDocument()
    expect(screen.queryByText("页面暂时无法显示")).not.toBeInTheDocument()
  })

  it('点击 Talent Pool 表格姓名打开半屏 Talent Card 并可切换全屏', async () => {
    installAppFetch()
    renderRoute('/talent-review')

    fireEvent.click(await screen.findByRole('link', { name: '示例校准人才' }))

    const dialog = await screen.findByRole('dialog', { name: 'Talent Card' })
    expect(dialog).toHaveAttribute('data-layout', 'drawer')

    fireEvent.click(screen.getByRole('button', { name: 'Expand Talent Card to full screen' }))
    expect(dialog).toHaveAttribute('data-layout', 'expanded')
    expect(screen.getByRole('button', { name: 'Restore Talent Card to half screen' })).toBeEnabled()
  })

  it('Talent Pool 支持 Readiness 多选及 Cross-GB、Cross-Function 筛选', async () => {
    installAppFetch()
    renderRoute('/talent-review')

    expect(await screen.findByText('2 of 2 Talent Cards')).toBeInTheDocument()

    const readinessHeader = screen.getByRole('columnheader', { name: /Readiness Level/ })
    fireEvent.click(within(readinessHeader).getByLabelText('Talent Pool Readiness Level filter'))
    fireEvent.click(within(readinessHeader).getByRole('checkbox', { name: 'Ready-Now' }))
    expect(screen.getByText('1 of 2 Talent Cards')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '示例校准人才' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: '第二示例人才' })).not.toBeInTheDocument()

    fireEvent.click(within(readinessHeader).getByRole('checkbox', { name: '2–3 yrs ready' }))
    expect(screen.getByText('2 of 2 Talent Cards')).toBeInTheDocument()

    const crossGbHeader = screen.getByRole('columnheader', { name: /Cross-GB/ })
    fireEvent.change(within(crossGbHeader).getByRole('combobox'), {
      target: { value: 'NO' },
    })
    expect(screen.getByText('1 of 2 Talent Cards')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '第二示例人才' })).toBeInTheDocument()

    const crossFunctionHeader = screen.getByRole('columnheader', { name: /Cross-Function/ })
    fireEvent.change(within(crossFunctionHeader).getByRole('combobox'), {
      target: { value: 'NO' },
    })
    expect(screen.getByText('0 of 2 Talent Cards')).toBeInTheDocument()
  })

  it('HR 管理员可从 Talent Pool 刷新 Excel 并更新列表', async () => {
    const invalidateSpy = vi.spyOn(QueryClient.prototype, 'invalidateQueries')
    const fetchMock = installAppFetch()
    renderRoute('/talent-review')

    const fileInput = await screen.findByLabelText('Refresh Talent Pool from Excel')
    fireEvent.change(fileInput, {
      target: {
        files: [new File(['fixture'], 'refresh.xlsx', {
          type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        })],
      },
    })

    expect(await screen.findByText('Talent Pool refreshed: 1 rows processed.')).toBeInTheDocument()
    expect(fetchMock.mock.calls.some(([input]) =>
      String(input).includes('/import/excel/preview'),
    )).toBe(true)
    expect(fetchMock.mock.calls.some(([input]) =>
      String(input).includes('/import/excel/commit'),
    )).toBe(true)
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['positions'] })
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['dashboard-summary'] })
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['talent-card-detail'] })
  })

  it('为未知地址显示 404 页面', () => {
    renderRoute('/unknown')

    expect(screen.getByRole('heading', { name: '页面不存在' })).toBeInTheDocument()
  })
})
