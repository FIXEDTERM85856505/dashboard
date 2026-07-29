import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from './App'
import { dashboardSummary, installDashboardFetch, positionPage } from './test/dashboardFixtures'
import { calibrationDetail, installCalibrationFetch } from './test/calibrationFixtures'


function installAppFetch() {
  let detail = calibrationDetail
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (url.includes('/talent-card')) {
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
    expect(await screen.findByText('AAA/POSITION-001')).toBeInTheDocument()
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

    fireEvent.click(await screen.findByRole('link', { name: '示例现任甲' }))

    expect(
      await screen.findByRole('dialog', { name: 'Talent Card' }),
    ).toBeInTheDocument()
    expect(await screen.findByLabelText('Name')).toBeEnabled()
  })

  it('Talent Card 通过下拉选择并在应用外壳内打开全页 Talent Card', async () => {
    installAppFetch()
    renderRoute('/')

    fireEvent.click(screen.getByRole('link', { name: 'Talent Pool' }))
    expect(await screen.findByRole('heading', { name: 'Talent Pool' })).toBeInTheDocument()

    const talentSelector = await screen.findByRole('combobox', { name: 'Select an incumbent' })
    fireEvent.focus(talentSelector)
    fireEvent.click(await screen.findByRole('option', { name: /示例现任甲/ }))
    fireEvent.click(screen.getByRole('button', { name: 'View Talent Card' }))

    expect(
      await screen.findByRole('heading', { name: 'Talent Card' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('main').querySelector('[data-layout="page"]')).not.toBeNull()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('complementary', { name: 'Main navigation' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Talent Pool' }).className).toContain(
      'activeNavItem',
    )
    expect(screen.getAllByRole('button', { name: 'Back to Talent Pool' }).length).toBeGreaterThan(0)

    fireEvent.click(screen.getAllByRole('button', { name: 'Back to Talent Pool' })[0])
    const restoredSelector = await screen.findByRole('combobox', { name: 'Select an incumbent' })
    expect(restoredSelector).toHaveValue('示例现任甲 · AAA/POSITION-001 · Alpha Engineering Lead')
    expect(screen.getByRole('button', { name: 'View Talent Card' })).toBeEnabled()
  })

  it('为未知地址显示 404 页面', () => {
    renderRoute('/unknown')

    expect(screen.getByRole('heading', { name: '页面不存在' })).toBeInTheDocument()
  })
})
