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
  vi.unstubAllGlobals()
})

describe('提名编辑器', () => {
  it('支持组合框键盘搜索、选择和焦点返回', async () => {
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
    const onChanged = renderEditor()

    const combobox = screen.getByRole('combobox', { name: '搜索并提名人才' })
    fireEvent.change(combobox, { target: { value: '示例' } })
    const option = await screen.findByRole('option', { name: /示例人才甲/ })
    expect(option).toHaveAttribute('aria-selected', 'true')

    fireEvent.keyDown(combobox, { key: 'Enter' })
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
    expect(await screen.findByText('人才搜索失败')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '重试' }))

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
    expect(await screen.findByText('没有匹配人才')).toBeInTheDocument()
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

    fireEvent.click(screen.getByRole('button', { name: '手工输入' }))
    fireEvent.change(screen.getByRole('textbox', { name: '手工提名姓名或备注' }), {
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

    const input = screen.getByRole('textbox', { name: /编辑.*手工内容/ })
    fireEvent.change(input, { target: { value: '未保存的手工内容' } })
    fireEvent.blur(input)

    expect(await screen.findByText('Save failed')).toBeInTheDocument()
    expect(input).toHaveValue('未保存的手工内容')
    fireEvent.click(screen.getByRole('button', { name: '重试' }))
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
    fireEvent.change(screen.getByRole('combobox', { name: '调整 示例人才甲 成熟度' }), {
      target: { value: 'READY_2_3_YEARS' },
    })
    await waitFor(() => expect(onChanged).toHaveBeenCalled())

    fireEvent.click(screen.getByRole('button', { name: '删除' }))
    expect(screen.getByRole('group', { name: '确认删除 示例人才甲' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '确认' }))
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(true)
    })
  })

  it('只读角色保留详情链接但不显示任何写入控件', () => {
    renderEditor([dropdownNomination, manualNomination], undefined, true)

    expect(screen.getByRole('link', { name: '示例人才甲' })).toBeInTheDocument()
    expect(screen.getByText('示例手工人才')).toBeInTheDocument()
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '删除' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '选择人才' })).not.toBeInTheDocument()
  })
})
