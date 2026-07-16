import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { DashboardPage } from './DashboardPage'
import {
  installDashboardFetch,
  positionPage,
} from '../test/dashboardFixtures'

function renderDashboard() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <DashboardPage />
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('Dashboard 交互', () => {
  it('展示空结果而不是错误', async () => {
    installDashboardFetch({
      ...positionPage,
      items: [],
      total: 0,
      total_pages: 0,
    })

    renderDashboard()

    expect(await screen.findByText('没有匹配的岗位')).toBeInTheDocument()
    expect(screen.getByText('0 matching results')).toBeInTheDocument()
  })

  it('请求失败时提供重试操作', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new Error('network unavailable'))
    vi.stubGlobal('fetch', fetchMock)

    renderDashboard()

    const retryButton = await screen.findByRole('button', { name: '重新加载' })
    expect(screen.getByRole('alert')).toBeInTheDocument()
    fireEvent.click(retryButton)

    await waitFor(() => expect(fetchMock.mock.calls.length).toBeGreaterThan(2))
  })

  it('防抖提交筛选并向请求传递取消信号', async () => {
    const fetchMock = installDashboardFetch()
    renderDashboard()
    await screen.findByText('AAA/POSITION-001')

    fireEvent.change(screen.getByLabelText('Division'), { target: { value: 'AAA' } })

    await waitFor(
      () => {
        expect(
          fetchMock.mock.calls.some(([input]) =>
            String(input).includes('division=AAA'),
          ),
        ).toBe(true)
      },
      { timeout: 1500 },
    )
    expect(
      fetchMock.mock.calls.every(([, init]) => init?.signal instanceof AbortSignal),
    ).toBe(true)
  })

  it('分页时请求下一页并保留工作台结构', async () => {
    const fetchMock = installDashboardFetch({
      ...positionPage,
      total: 26,
      total_pages: 2,
    })
    renderDashboard()
    await screen.findByText('AAA/POSITION-001')

    fireEvent.click(screen.getByRole('button', { name: '下一页' }))

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([input]) => String(input).includes('page=2')),
      ).toBe(true)
    })
    expect(screen.getByRole('heading', { name: 'Positions' })).toBeInTheDocument()
  })

  it('表格滚动区域支持键盘焦点', async () => {
    installDashboardFetch()
    renderDashboard()
    await screen.findByText('AAA/POSITION-001')

    const tableViewport = screen.getByLabelText('岗位概览表格')
    tableViewport.focus()

    expect(tableViewport).toHaveFocus()
    expect(screen.getByText('Total positions')).toBeInTheDocument()
  })
})
