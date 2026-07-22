import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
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
  const result = render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return { client, ...result }
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('Dashboard 交互', () => {
  it('不再显示 SL2 文案或 Excel 上传区', async () => {
    installDashboardFetch()
    renderDashboard()

    await screen.findByText('AAA/POSITION-001')

    expect(screen.queryByText('SL2 succession planning')).not.toBeInTheDocument()
    expect(
      screen.queryByRole('heading', { name: '更新岗位与在岗人员数据' }),
    ).not.toBeInTheDocument()
    expect(
      screen.queryByLabelText('选择岗位与在岗人员 Excel 文件'),
    ).not.toBeInTheDocument()
  })

  it('展示空结果而不是错误', async () => {
    installDashboardFetch({
      ...positionPage,
      items: [],
      total: 0,
      total_pages: 0,
    })

    renderDashboard()

    expect(await screen.findByText('No matching positions')).toBeInTheDocument()
    expect(screen.getByText('0 matching results')).toBeInTheDocument()
  })

  it('请求失败时提供重试操作', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new Error('network unavailable'))
    vi.stubGlobal('fetch', fetchMock)

    renderDashboard()

    const retryButton = await screen.findByRole('button', { name: 'Retry' })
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

  it('组织、职能和地点筛选提供与结果一致的下拉选项', async () => {
    installDashboardFetch()
    renderDashboard()
    await screen.findByText('AAA/POSITION-001')

    expect(screen.getByRole('combobox', { name: 'Division' })).toHaveValue('')
    expect(screen.getByRole('option', { name: 'AAA' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Engineering' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'CN' })).toBeInTheDocument()
  })

  it('分页时请求下一页并保留工作台结构', async () => {
    const fetchMock = installDashboardFetch({
      ...positionPage,
      total: 26,
      total_pages: 2,
    })
    renderDashboard()
    await screen.findByText('AAA/POSITION-001')

    fireEvent.click(screen.getByRole('button', { name: 'Next' }))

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

    const tableViewport = screen.getByLabelText('Position overview table')
    tableViewport.focus()

    expect(tableViewport).toHaveFocus()
    expect(screen.getByText('Total positions')).toBeInTheDocument()
  })

  it('岗位关键词支持从固定向下的人员列表框中选择', async () => {
    installDashboardFetch()
    renderDashboard()
    await screen.findByText('AAA/POSITION-001')

    const searchInput = screen.getByRole('combobox', { name: 'Search positions or incumbents' })
    fireEvent.focus(searchInput)

    expect(screen.getByRole('listbox', { name: 'Incumbent suggestions' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('option', { name: /示例现任甲/ }))

    expect(searchInput).toHaveValue('示例现任甲')
    expect(searchInput).toHaveAttribute('aria-expanded', 'false')
  })

  it('提名成熟度修改后刷新 Administration 和 Talent Review 数据', async () => {
    const fetchMock = installDashboardFetch()
    const { client } = renderDashboard()
    const invalidateSpy = vi.spyOn(client, 'invalidateQueries')
    await screen.findByText('AAA/POSITION-001')

    fireEvent.change(
      screen.getByRole('combobox', { name: 'Change readiness for 示例人才乙' }),
      { target: { value: 'READY_2_3_YEARS' } },
    )

    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input, init]) =>
        String(input).endsWith('/nominations/nomination-1') && init?.method === 'PATCH',
      )).toBe(true)
      expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['managed-talents'] })
      expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['talent-review-cards'] })
    })
  })

  it('在岗人员有稳定人才标识时链接到 Talent Card', async () => {
    installDashboardFetch()
    renderDashboard()

    expect(await screen.findByRole('link', { name: '示例现任甲' })).toHaveAttribute(
      'href',
      '/positions/position-1/talents/talent-incumbent-1/talent-card?year=2027',
    )
  })

  it('在岗人员缺少稳定人才标识时保持纯文本', async () => {
    installDashboardFetch({
      ...positionPage,
      items: positionPage.items.map((position) => ({
        ...position,
        incumbent_talent_id: null,
      })),
    })
    renderDashboard()

    expect(await screen.findByText('示例现任甲')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: '示例现任甲' })).not.toBeInTheDocument()
  })
})
