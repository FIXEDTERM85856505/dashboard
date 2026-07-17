import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from './App'
import { installDashboardFetch } from './test/dashboardFixtures'
import { installCalibrationFetch } from './test/calibrationFixtures'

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
  vi.unstubAllGlobals()
})

describe('应用路由', () => {
  it('渲染 Dashboard 和岗位数据', async () => {
    installDashboardFetch()

    renderRoute('/')

    expect(screen.getByRole('heading', { name: 'Position Dashboard' })).toBeInTheDocument()
    expect(await screen.findByText('AAA/POSITION-001')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: '返回 Position Dashboard' })).not.toBeInTheDocument()
  })

  it('渲染岗位人才校准详情上下文', async () => {
    installCalibrationFetch()
    renderRoute('/positions/position-1/talents/talent-2/calibration?year=2027')

    expect(await screen.findByRole('heading', { name: 'Ready for AAA/POSITION-001' })).toBeInTheDocument()
    expect(screen.getByText('示例校准人才')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Calibration Meeting Result' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '返回 Position Dashboard' })).toHaveAttribute(
      'href',
      '/',
    )
  })

  it('通过独立路由渲染只读 Talent Card', async () => {
    installCalibrationFetch()
    renderRoute('/positions/position-1/talents/talent-2/talent-card?year=2027')

    expect(
      await screen.findByRole('heading', { name: 'Talent Calibration Record' }),
    ).toBeInTheDocument()
    expect(screen.getByLabelText('Competency & Leadership')).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Save Draft' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Submit' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: '返回 Position Dashboard' })).toHaveAttribute(
      'href',
      '/',
    )
  })

  it('为未知地址显示 404 页面', () => {
    renderRoute('/unknown')

    expect(screen.getByRole('heading', { name: '页面不存在' })).toBeInTheDocument()
  })
})
