import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthContext, stateFor } from '../auth/authState'
import { calibrationDetail } from '../test/calibrationFixtures'
import { TalentCardDrawer } from './TalentCardDrawer'

function installTalentCardFetch() {
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    void init
    const url = String(input)
    if (url.includes('/talent-card')) {
      return Promise.resolve({
        ok: true,
        status: 200,
        json: async () => calibrationDetail,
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
  it('编辑者可以保存人员、岗位、评估和会议结果的一次性更新', async () => {
    const fetchMock = installTalentCardFetch()
    const { client } = renderDrawer()
    const invalidateSpy = vi.spyOn(client, 'invalidateQueries')

    const name = await screen.findByLabelText('Name')
    fireEvent.change(name, { target: { value: '虚构修改人员' } })
    fireEvent.change(screen.getByLabelText('Gender title'), { target: { value: 'female' } })
    expect(name).toHaveValue('Mrs. 虚构修改人员')
    expect(screen.getByRole('img', { name: /female gender selected/ })).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Position name'), { target: { value: '虚构修改岗位' } })
    fireEvent.change(screen.getByLabelText('Position level'), { target: { value: 'L6' } })
    fireEvent.change(screen.getByLabelText('Position division'), { target: { value: 'VM' } })
    fireEvent.change(screen.getByLabelText('Position function'), { target: { value: 'LOG' } })
    fireEvent.change(screen.getByLabelText('Position location'), { target: { value: 'Suzhou' } })
    fireEvent.change(screen.getByLabelText('Competency & Leadership'), { target: { value: '虚构更新评估' } })
    fireEvent.change(screen.getByLabelText('Ready-Now for position'), { target: { value: 'Ready now' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input, init]) =>
        String(input).endsWith('/talent-card/2027') && init?.method === 'PUT',
      )).toBe(true)
    })
    const saveCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'PUT')
    const payload = JSON.parse(String(saveCall?.[1]?.body))
    expect(payload).toMatchObject({
      talent: { version: 1, display_name: 'Mrs. 虚构修改人员' },
      position: {
        version: 1,
        position_name: '虚构修改岗位',
        position_level: 'L6',
        division: 'VM',
        function_name: 'LOG',
        location: 'Suzhou',
      },
      assessment: { version: 1, competency_leadership: '虚构更新评估' },
      meeting_result: { version: 0, ready_now_result: 'Ready now' },
    })
    expect(JSON.stringify(payload)).not.toContain('employee_ref')
    await waitFor(() => {
      expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['managed-talents'] })
      expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['talent-review-cards'] })
    })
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

  it('Viewer 只能查看，不会获得保存或修改控件', async () => {
    installTalentCardFetch()
    renderDrawer(true)

    expect(await screen.findByLabelText('Name')).toBeDisabled()
    expect(screen.getByLabelText('Gender title')).toBeDisabled()
    expect(screen.getByRole('heading', { name: 'Work history' })).toBeInTheDocument()
    const checks = screen.getByRole('complementary', { name: 'Talent checks' })
    expect(checks.querySelectorAll('dl > div')).toHaveLength(6)
    expect(Array.from(checks.querySelectorAll('dt')).map((node) => node.textContent)).toEqual([
      'Performance checklatest performance >= ++',
      'Tenure checkcurrent position >2 yrs',
      'Retirement checkRetirement yrs >5',
      'TP Info',
      'TP2 Career Element',
      'Readiness Pool',
    ])
    expect(Array.from(checks.querySelectorAll('dd')).map((node) => node.textContent)).toEqual([
      'Meet',
      'Meet',
      'Not available',
      'TP2',
      'Not available',
      'Ready-now',
    ])
    expect(screen.getByRole('img', { name: /Profile avatar placeholder/ })).toBeInTheDocument()
    expect(screen.queryByText('Mobility Check')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Competency & Leadership')).toBeDisabled()
    expect(screen.getByLabelText('Ready-Now for position')).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Save changes' })).toBeDisabled()
    expect(screen.getByText('Your current role has read-only access.')).toBeInTheDocument()
  })

  it('全页呈现没有 dialog，并可返回人员选择', async () => {
    installTalentCardFetch()
    renderDrawer(false, 'page')

    expect(await screen.findByText('Talent Card')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(document.querySelector('[data-layout="page"]')).not.toBeNull()

    fireEvent.click(screen.getAllByRole('button', { name: 'Back to people' })[0])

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
