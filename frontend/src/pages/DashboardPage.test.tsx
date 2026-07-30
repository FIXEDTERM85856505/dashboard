import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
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
  window.sessionStorage.clear()
})

describe('Dashboard 交互', () => {
  it('不再显示 SL2 文案或 Excel 上传区', async () => {
    installDashboardFetch()
    renderDashboard()

    await screen.findByText('Alpha Engineering Lead')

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
    expect(screen.queryByText(/matching results/)).not.toBeInTheDocument()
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
    await screen.findByText('Alpha Engineering Lead')

    fireEvent.click(screen.getByRole('button', { name: 'Division' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'AAA' }))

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

  it.each([
    ["Division", "AAA", "division=AAA"],
    ["Function", "Engineering", "function_name=Engineering"],
    ["Location", "CN", "location=CN"],
  ])("%s 多选时保持展开，点击外部后收起", async (label, option, filterParameter) => {
    const fetchMock = installDashboardFetch()
    renderDashboard()
    await screen.findByText("Alpha Engineering Lead")

    const trigger = screen.getByRole("button", { name: label })
    fireEvent.click(trigger)
    fireEvent.click(screen.getByRole("checkbox", { name: option }))

    const details = trigger.closest("details")
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input]) =>
        String(input).includes(filterParameter),
      )).toBe(true)
      expect(details).toHaveAttribute("open")
    }, { timeout: 1500 })

    fireEvent.pointerDown(document.body)
    await waitFor(() => expect(details).not.toHaveAttribute("open"))
  })

  it('岗位级别、组织、职能和地点筛选提供与结果一致的下拉选项', async () => {
    const fetchMock = installDashboardFetch()
    renderDashboard()
    await screen.findByText('Alpha Engineering Lead')

    expect(screen.getByRole('button', { name: 'Division' })).toHaveTextContent('All')
    expect(screen.getByRole('checkbox', { name: 'AAA' })).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Engineering' })).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'CN' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'L1' })).toBeInTheDocument()
    fireEvent.change(screen.getByRole('combobox', { name: 'Position level' }), {
      target: { value: 'L1' },
    })
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input]) =>
        String(input).includes('position_level=L1'),
      )).toBe(true)
    })
  })

  it('职位筛选区移除 Readiness level、Cross-GB 和 Cross-function', async () => {
    installDashboardFetch()
    renderDashboard()
    await screen.findByText('Alpha Engineering Lead')

    expect(screen.queryByRole('button', { name: 'Clear filters' })).not.toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'Ready-Now' })).toBeInTheDocument()
    expect(screen.queryByRole('combobox', { name: 'Readiness level' })).not.toBeInTheDocument()
    expect(screen.queryByRole('combobox', { name: 'Cross-GB' })).not.toBeInTheDocument()
    expect(screen.queryByRole('combobox', { name: 'Cross-function' })).not.toBeInTheDocument()
    const metrics = within(screen.getByRole('region', { name: 'Coverage metrics' }))
    expect(metrics.getByText('Total successor')).toBeInTheDocument()
    expect(metrics.getByText('Position with 2 successors')).toBeInTheDocument()
    expect(metrics.getByText('Position with 1 Ready-Now successor')).toBeInTheDocument()
    expect(metrics.getByText('Position with 1 Cross-GB successor')).toBeInTheDocument()
    expect(metrics.queryByText('Potential Position Vacancy')).not.toBeInTheDocument()
  })

  it('将岗位空缺筛选显示为 Flag Position，并保留定义提示和 Yes / No 语义', async () => {
    const fetchMock = installDashboardFetch()
    renderDashboard()
    await screen.findByText('Alpha Engineering Lead')

    const vacancyRiskFilter = screen.getByRole('combobox', {
      name: 'Flag Position',
    })
    const definitionButton = screen.getByRole('button', {
      name: 'Show Flag Position definition',
    })
    expect(definitionButton).toHaveAccessibleDescription(
      'Potential Position Vacancy within 2 years',
    )
    expect(screen.getByRole('columnheader', { name: 'Flag Position' })).toBeInTheDocument()
    expect(screen.getByRole('button', {
      name: 'Show table Flag Position definition',
    })).toHaveAccessibleDescription('Potential Position Vacancy within 2 years')
    expect(within(vacancyRiskFilter).getByRole('option', { name: 'Yes' })).toHaveValue('true')
    expect(within(vacancyRiskFilter).getByRole('option', { name: 'No' })).toHaveValue('false')
    expect(within(screen.getByLabelText('Position overview table')).getByText('Yes')).toBeInTheDocument()

    fireEvent.change(vacancyRiskFilter, { target: { value: 'false' } })
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input]) =>
        String(input).includes('vacancy_risk=false'),
      )).toBe(true)
    })
  })

  it('可单独切换 Flag Position 并提交当前版本', async () => {
    const fetchMock = installDashboardFetch()
    renderDashboard()
    await screen.findByText('Alpha Engineering Lead')

    fireEvent.click(screen.getByRole('button', {
      name: 'Set Flag Position to No for Alpha Engineering Lead',
    }))

    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input, init]) =>
        String(input).endsWith('/positions/position-1/flag')
        && init?.method === 'PATCH'
        && init.body === JSON.stringify({ vacancy_risk: false, version: 1 }),
      )).toBe(true)
    })
  })

  it('分页时请求下一页并保留工作台结构', async () => {
    const fetchMock = installDashboardFetch({
      ...positionPage,
      total: 26,
      total_pages: 2,
    })
    renderDashboard()
    await screen.findByText('Alpha Engineering Lead')

    fireEvent.click(screen.getByRole('button', { name: 'Next' }))

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([input]) => String(input).includes('page=2')),
      ).toBe(true)
    })
    expect(screen.getByLabelText('Position list')).toBeInTheDocument()
  })

  it('表格滚动区域支持键盘焦点', async () => {
    installDashboardFetch()
    renderDashboard()
    await screen.findByText('Alpha Engineering Lead')

    const tableViewport = screen.getByLabelText('Position overview table')
    tableViewport.focus()

    expect(tableViewport).toHaveFocus()
    expect(screen.getByText('Total positions')).toBeInTheDocument()
  })

  it('岗位关键词支持从固定向下的人员列表框中选择', async () => {
    installDashboardFetch()
    renderDashboard()
    await screen.findByText('Alpha Engineering Lead')

    const searchInput = screen.getByRole('combobox', { name: 'Free Search' })
    fireEvent.focus(searchInput)

    expect(screen.getByRole('listbox', { name: 'Incumbent suggestions' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('option', { name: /示例人才乙/ }))

    expect(searchInput).toHaveValue('示例人才乙')
    expect(searchInput).toHaveAttribute('aria-expanded', 'false')
  })

  it('人员下拉优先显示完整岗位部门，岗位列仅显示名称', async () => {
    installDashboardFetch({
      ...positionPage,
      items: positionPage.items.map((position) => ({
        ...position,
        position_code: "POS-0001",
        position_name: "MA/BDO6-CN",
      })),
    })
    renderDashboard()
    await screen.findByText("MA/BDO6-CN")

    fireEvent.focus(screen.getByRole('combobox', { name: 'Free Search' }))
    expect(screen.getByRole('option', { name: /示例人才乙.*Alpha Engineering Lead/ })).toBeInTheDocument()
    expect(screen.queryByRole('option', { name: /AAA\/POSITION-001 · AAA/ })).not.toBeInTheDocument()

    const positionCell = screen.getByText('MA/BDO6-CN').closest('td')
    expect(positionCell).toHaveTextContent('MA/BDO6-CN')
    expect(positionCell).not.toHaveTextContent('POS-0001')
  })

  it('职位表不显示候选人旁的成熟度快捷编辑', async () => {
    installDashboardFetch()
    renderDashboard()
    await screen.findByText('Alpha Engineering Lead')

    expect(
      screen.queryByRole('combobox', { name: 'Change readiness for 示例人才乙' }),
    ).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: '示例人才乙' })).toBeInTheDocument()
  })

  it('从 Talent Card 返回时恢复筛选、页码和表格滚动位置', async () => {
    window.sessionStorage.setItem('spl-dashboard-view-state', JSON.stringify({
      filters: {
        q: 'Mr. 示例现任甲', positionLevel: 'L1', division: 'AAA',
        functionName: 'Engineering', location: 'CN',
        vacancyRisk: 'false', readiness: 'READY_2_3_YEARS',
        crossGb: 'true', crossFunction: 'false',
      },
      page: 2,
      scrollLeft: 120,
      scrollTop: 48,
    }))
    const fetchMock = installDashboardFetch({
      ...positionPage, total: 26, total_pages: 2,
    })

    renderDashboard()

    await screen.findByText('Alpha Engineering Lead')
    await waitFor(() => {
      expect(screen.getByRole('combobox', { name: 'Free Search' })).toHaveValue('Mr. 示例现任甲')
      expect(screen.getByRole('combobox', { name: 'Position level' })).toHaveValue('L1')
      expect(screen.getByRole('button', { name: 'Division' })).toHaveTextContent('1 selected')
      expect(screen.queryByRole('combobox', { name: 'Readiness level' })).not.toBeInTheDocument()
      expect(screen.queryByRole('combobox', { name: 'Cross-GB' })).not.toBeInTheDocument()
      expect(screen.queryByRole('combobox', { name: 'Cross-function' })).not.toBeInTheDocument()
    })
    expect(fetchMock.mock.calls.every(([input]) => {
      const url = String(input)
      return !url.includes('readiness=')
        && !url.includes('cross_gb=')
        && !url.includes('cross_function=')
    })).toBe(true)
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input]) => String(input).includes('page=2'))).toBe(true)
    })
    const viewport = screen.getByLabelText('Position overview table')
    await waitFor(() => {
      expect(viewport.scrollLeft).toBe(120)
      expect(viewport.scrollTop).toBe(48)
    })
    Object.defineProperty(viewport, 'scrollLeft', { configurable: true, value: 180 })
    Object.defineProperty(viewport, 'scrollTop', { configurable: true, value: 72 })
    fireEvent.scroll(viewport)
    expect(JSON.parse(window.sessionStorage.getItem('spl-dashboard-view-state') || '{}')).toMatchObject({
      page: 2, scrollLeft: 180, scrollTop: 72,
    })
  })

  it('在岗人员有稳定人才标识时链接到 Talent Card', async () => {
    installDashboardFetch()
    renderDashboard()

    const incumbentLink = await screen.findByRole("link", { name: "Mr. 示例现任甲" })
    expect(incumbentLink).toHaveAttribute(
      "href",
      "/positions/position-1/talents/talent-incumbent-1/talent-card?year=2027",
    )
    expect(incumbentLink.className).toContain("incumbentLink")
  })

  it("以 Ms 或 Mr 开头的 Incumbent 均显示为可点击蓝框", async () => {
    installDashboardFetch({
      ...positionPage,
      items: positionPage.items.map((position) => ({
        ...position,
        incumbent_name: "Ms Example incumbent",
      })),
    })
    renderDashboard()

    const incumbentLink = await screen.findByRole("link", { name: "Ms Example incumbent" })
    expect(incumbentLink.className).toContain("incumbentLink")
    expect(incumbentLink).toHaveAttribute(
      "href",
      "/positions/position-1/talents/talent-incumbent-1/talent-card?year=2027",
    )
  })

  it("不带 Mr 或 Ms 称谓的 Incumbent 即使有 Talent Card 也保持纯文本", async () => {
    installDashboardFetch({
      ...positionPage,
      items: positionPage.items.map((position) => ({
        ...position,
        incumbent_name: "External incumbent",
      })),
    })
    renderDashboard()

    expect(await screen.findByText("External incumbent")).toBeInTheDocument()
    expect(screen.queryByRole("link", { name: "External incumbent" })).not.toBeInTheDocument()
  })

  it("Mrs Incumbent 即使有 Talent Card 也保持纯文本", async () => {
    installDashboardFetch({
      ...positionPage,
      items: positionPage.items.map((position) => ({
        ...position,
        incumbent_name: "Mrs Example incumbent",
      })),
    })
    renderDashboard()

    expect(await screen.findByText("Mrs Example incumbent")).toBeInTheDocument()
    expect(screen.queryByRole("link", { name: "Mrs Example incumbent" })).not.toBeInTheDocument()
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

    expect(await screen.findByText('Mr. 示例现任甲')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Mr. 示例现任甲' })).not.toBeInTheDocument()
  })
})
