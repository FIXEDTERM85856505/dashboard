import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { NominationSummary } from '../../api/dashboard'
import { NominationEditor } from './NominationEditor'

const dropdownNomination: NominationSummary = {
  id: 'nomination-dropdown',
  talent_id: 'talent-1',
  display_name: '示例人才甲',
  source_type: 'DROPDOWN',
  manual_input: null,
  cross_gb: false,
  readiness: 'READY_NOW',
  nomination_note: '',
  sort_order: 1,
  version: 1,
}

const manualNomination: NominationSummary = {
  id: 'nomination-manual',
  talent_id: null,
  display_name: null,
  source_type: 'MANUAL',
  manual_input: '示例手工人才',
  cross_gb: false,
  readiness: 'READY_NOW',
  nomination_note: '原备注',
  sort_order: 2,
  version: 1,
}

function jsonResponse(payload: unknown, status = 200) {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  })
}

function renderEditor(
  nominations: NominationSummary[] = [],
  onChanged = vi.fn(async () => undefined),
  readOnly = false,
) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  render(
    <QueryClientProvider client={client}>
      <NominationEditor
        positionId="position-1"
        readiness="READY_NOW"
        label="Ready-now"
        nominations={nominations}
        onChanged={onChanged}
        readOnly={readOnly}
      />
    </QueryClientProvider>,
  )
  return onChanged
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('提名编辑器', () => {
  it('首次点击展开候选人，选择后经 Save 二次确认才创建提名', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/talents/search')) {
        return jsonResponse([
          {
            id: 'talent-1',
            display_name: '示例人才甲',
            division: 'AAA',
            function_name: 'Engineering',
            location: 'CN',
            associated_position_count: 1,
          },
        ])
      }
      return jsonResponse({
        ...dropdownNomination,
        position_id: 'position-1',
      }, 201)
    })
    vi.stubGlobal('fetch', fetchMock)
    const confirmMock = vi
      .spyOn(window, 'confirm')
      .mockReturnValueOnce(false)
      .mockReturnValueOnce(true)
    const onChanged = renderEditor()

    const combobox = screen.getByRole('combobox', { name: 'Search and nominate talent' })
    fireEvent.click(screen.getByRole('button', { name: 'Select talent' }))
    expect(combobox).toHaveFocus()
    expect(combobox).toHaveAttribute('aria-expanded', 'true')
    const option = await screen.findByRole('option', { name: /示例人才甲/ })
    expect(option).toHaveAttribute('aria-selected', 'true')

    fireEvent.keyDown(combobox, { key: 'Enter' })
    expect(screen.getByText(/Selected:/)).toBeInTheDocument()
    expect(fetchMock.mock.calls.some(([input]) => String(input).includes('/nominations'))).toBe(false)

    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(confirmMock).toHaveBeenCalledWith(
      'Save “示例人才甲” as Ready-now talent?',
    )
    expect(fetchMock.mock.calls.some(([input]) => String(input).includes('/nominations'))).toBe(false)

    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input]) => String(input).includes('/nominations'))).toBe(true)
      expect(onChanged).toHaveBeenCalled()
    })
    expect(combobox).toHaveFocus()
  })

  it('展示搜索失败并允许重试', async () => {
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(new Error('network unavailable'))
      .mockImplementation(() => jsonResponse([]))
    vi.stubGlobal('fetch', fetchMock)
    renderEditor()

    fireEvent.change(screen.getByRole('combobox'), { target: { value: '示例' } })
    expect(await screen.findByText('Talent search failed')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
    expect(await screen.findByText('No matching talent found')).toBeInTheDocument()
  })

  it('手工输入停顿后自动创建并显示保存状态', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      void input
      void init
      return jsonResponse(
        {
          ...manualNomination,
          id: 'created-manual',
          position_id: 'position-1',
        },
        201,
      )
    })
    vi.stubGlobal('fetch', fetchMock)
    const onChanged = renderEditor()

    fireEvent.click(screen.getByRole('button', { name: 'Manual entry' }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Manual nomination name or note' }), {
      target: { value: '  示例手工新人才  ' },
    })

    await waitFor(() => expect(fetchMock).toHaveBeenCalled(), { timeout: 1600 })
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toMatchObject({
      source_type: 'MANUAL',
      manual_input: '示例手工新人才',
    })
    await waitFor(() => expect(onChanged).toHaveBeenCalled())
    expect(screen.getByText('Saved')).toBeInTheDocument()
  })

  it('自动保存失败时保留内容并可重试', async () => {
    const fetchMock = vi
      .fn()
      .mockImplementationOnce(() => jsonResponse({ error: {} }, 500))
      .mockImplementation(() =>
        jsonResponse({
          ...manualNomination,
          manual_input: '未保存的手工内容',
          position_id: 'position-1',
        }),
      )
    vi.stubGlobal('fetch', fetchMock)
    renderEditor([manualNomination])

    const input = screen.getByRole('textbox', { name: /Edit manual content for/ })
    fireEvent.change(input, { target: { value: '未保存的手工内容' } })
    fireEvent.blur(input)

    expect(await screen.findByText('Save failed')).toBeInTheDocument()
    expect(input).toHaveValue('未保存的手工内容')
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
    expect((await screen.findAllByText('Saved')).length).toBeGreaterThan(0)
  })

  it('支持成熟度调整、删除确认与详情链接', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      void input
      if (init?.method === 'DELETE') {
        return jsonResponse(undefined, 204)
      }
      return jsonResponse({
        ...dropdownNomination,
        readiness: 'READY_2_3_YEARS',
        position_id: 'position-1',
      })
    })
    vi.stubGlobal('fetch', fetchMock)
    const onChanged = renderEditor([dropdownNomination])

    expect(screen.getByRole('link', { name: '示例人才甲' })).toHaveAttribute(
      'href',
      '/positions/position-1/talents/talent-1/calibration?year=2027',
    )
    fireEvent.change(screen.getByRole('combobox', { name: 'Change readiness for 示例人才甲' }), {
      target: { value: 'READY_2_3_YEARS' },
    })
    await waitFor(() => expect(onChanged).toHaveBeenCalled())

    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
    expect(screen.getByRole('group', { name: 'Confirm deletion of 示例人才甲' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }))
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(true)
    })
  })

  it('只读角色保留详情链接但不显示任何写入控件', () => {
    renderEditor([dropdownNomination, manualNomination], undefined, true)

    expect(screen.getByRole('link', { name: '示例人才甲' })).toBeInTheDocument()
    expect(screen.getByText('示例手工人才')).toBeInTheDocument()
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Delete' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Select talent' })).not.toBeInTheDocument()
  })
})
