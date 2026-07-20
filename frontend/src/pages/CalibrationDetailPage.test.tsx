import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { calibrationDetail, installCalibrationFetch } from '../test/calibrationFixtures'
import { AuthContext, stateFor } from '../auth/authState'
import { CalibrationDetailPage } from './CalibrationDetailPage'

function renderDetail(
  route = '/positions/position-1/talents/talent-2/calibration?year=2027',
  readOnly = false,
  mode: 'calibration' | 'talent-card' = 'calibration',
) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const authState = stateFor({
    id: 'viewer-1',
    display_name: '虚构查看者',
    email: null,
    roles: readOnly ? ['VIEWER'] : ['CALIBRATION_EDITOR'],
    position_ids: ['position-1'],
    all_positions: false,
    development_identity: false,
  })
  return render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={authState}>
        <MemoryRouter initialEntries={[route]}>
          <Routes>
            <Route
              path={mode === 'talent-card'
                ? '/positions/:positionId/talents/:talentId/talent-card'
                : '/positions/:positionId/talents/:talentId/calibration'}
              element={<CalibrationDetailPage mode={mode} />}
            />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('校准详情', () => {
  it('展示聚合上下文、共享提示、规则占位和可访问表单', async () => {
    installCalibrationFetch()
    renderDetail()

    expect(await screen.findByRole('heading', { name: 'Talent Review' })).toBeInTheDocument()
    expect(screen.getByText(/共享评估/)).toBeInTheDocument()
    expect(screen.getAllByText('MEET')).toHaveLength(2)
    expect(screen.getByLabelText('Competency & Leadership')).toHaveValue('现有领导力评估')
    expect(screen.getByRole('button', { name: 'Submit' })).toBeDisabled()
  })

  it('Career Elements 变更需要确认，确认后自动保存', async () => {
    const fetchMock = installCalibrationFetch()
    const confirmMock = vi
      .spyOn(window, 'confirm')
      .mockReturnValueOnce(false)
      .mockReturnValueOnce(true)
    renderDetail()

    const careerElement = await screen.findByLabelText('Cross-Division')
    fireEvent.click(careerElement)
    expect(careerElement).not.toBeChecked()
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'PATCH')).toBe(false)

    fireEvent.click(careerElement)
    expect(careerElement).toBeChecked()
    fireEvent.blur(careerElement)

    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'PATCH')).toBe(true)
    })
    const saveCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'PATCH')
    expect(JSON.parse(String(saveCall?.[1]?.body))).toMatchObject({
      cross_division: true,
    })
    confirmMock.mockRestore()
  })

  it('Viewer 可以读取校准详情但所有写入控件均禁用', async () => {
    installCalibrationFetch()
    renderDetail(undefined, true)

    expect(await screen.findByRole('heading', { name: 'Talent Review' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save Draft' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Submit' })).toBeDisabled()
    expect(screen.getByLabelText('Competency & Leadership')).toBeDisabled()
    expect(screen.getByLabelText('Cross-Division')).toBeDisabled()
    expect(screen.getByLabelText('Ready-now for position')).toBeDisabled()
  })

  it('Talent Card 使用独立读取接口并以 INCUMBENT 语义只读展示', async () => {
    const fetchMock = installCalibrationFetch({
      ...calibrationDetail,
      nominations: [],
    })
    renderDetail(
      '/positions/position-1/talents/talent-incumbent-1/talent-card?year=2027',
      false,
      'talent-card',
    )

    expect(
      await screen.findByRole('heading', { name: 'Talent Review' }),
    ).toBeInTheDocument()
    expect(screen.getByText('INCUMBENT')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save Draft' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Submit' })).not.toBeInTheDocument()
    expect(screen.queryByText('Saved')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Competency & Leadership')).toBeDisabled()
    expect(screen.getByLabelText('Ready-now for position')).toBeDisabled()
    expect(String(fetchMock.mock.calls[0][0])).toContain('/talent-card?year=2027')
  })

  it('评估和会议结果分别自动保存', async () => {
    const fetchMock = installCalibrationFetch()
    renderDetail()
    const assessment = await screen.findByLabelText('Competency & Leadership')
    fireEvent.change(assessment, { target: { value: '更新评估' } })
    fireEvent.blur(assessment)
    const result = screen.getByLabelText('Ready-now for position')
    fireEvent.change(result, { target: { value: '更新会议草稿' } })
    fireEvent.blur(result)

    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input, init]) => String(input).includes('/assessment') && init?.method === 'PATCH')).toBe(true)
      expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'PUT')).toBe(true)
    })
    const assessmentCall = fetchMock.mock.calls.find(([input]) => String(input).includes('/assessment'))
    const draftCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'PUT')
    expect(JSON.parse(String(assessmentCall?.[1]?.body))).toMatchObject({ version: 1 })
    expect(JSON.parse(String(draftCall?.[1]?.body))).toMatchObject({ version: 0 })
  })

  it('提交当前版本并在成功后切换为只读', async () => {
    const detail = {
      ...calibrationDetail,
      meeting_result: {
        ...calibrationDetail.meeting_result,
        id: 'result-1',
        version: 2,
      },
    }
    const fetchMock = installCalibrationFetch(detail)
    renderDetail()

    const submit = await screen.findByRole('button', { name: 'Submit' })
    expect(submit).toBeEnabled()
    fireEvent.click(submit)

    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input, init]) =>
        String(input).endsWith('/submit') && init?.method === 'POST',
      )).toBe(true)
    })
    const submitCall = fetchMock.mock.calls.find(([input]) => String(input).endsWith('/submit'))
    expect(JSON.parse(String(submitCall?.[1]?.body))).toEqual({ version: 2 })
    expect(await screen.findByRole('button', { name: 'Submitted' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Save Draft' })).toBeDisabled()
    expect(screen.getByLabelText('Ready-now for position')).toBeDisabled()
  })

  it('保存失败时保留输入并允许区域重试', async () => {
    let failed = false
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      void input
      if (!init?.method || init.method === 'GET') {
        return Promise.resolve({ ok: true, status: 200, json: async () => calibrationDetail })
      }
      if (!failed) {
        failed = true
        return Promise.resolve({ ok: false, status: 500, json: async () => ({ error: {} }) })
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({ ...calibrationDetail.assessment, ...JSON.parse(String(init.body)) }) })
    })
    vi.stubGlobal('fetch', fetchMock)
    renderDetail()
    const field = await screen.findByLabelText('Potential & Willingness')
    fireEvent.change(field, { target: { value: '未保存评估' } })
    fireEvent.blur(field)

    expect(await screen.findByText('Save failed')).toBeInTheDocument()
    expect(field).toHaveValue('未保存评估')
    fireEvent.click(screen.getByRole('button', { name: '重试' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3))
  })

  it('未保存修改触发离页保护，非法年度聚焦错误摘要', async () => {
    installCalibrationFetch()
    renderDetail()
    const field = await screen.findByLabelText('Development Action · position / capability / timeline / owner')
    fireEvent.change(field, { target: { value: '尚未保存' } })
    const event = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(true)

    cleanup()
    renderDetail('/positions/position-1/talents/talent-2/calibration?year=1999')
    const alert = screen.getByRole('alert')
    await waitFor(() => expect(alert).toHaveFocus())
    expect(screen.getByRole('heading', { name: '校准年度无效' })).toBeInTheDocument()
  })
})
