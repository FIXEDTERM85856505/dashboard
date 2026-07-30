import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthContext, stateFor } from '../auth/authState'
import type { ManagedTalent } from '../api/talents'
import { AdministrationPage } from './AdministrationPage'

const managedTalent: ManagedTalent = {
  id: 'talent-1',
  employee_ref: 'EMP-001',
  display_name: '示例人员甲',
  grade: 'SL2',
  division: 'MA',
  function_name: 'CTG',
  location: 'Nanjing',
  performance: '++',
  tp_info: 'TP2',
  tp_year: 2027,
  current_position_since: '2022-05-01',
  retirement_countdown: '12Y',
  tenure_count: '4Y',
  is_unstable: false,
  key_to_retain: true,
  is_active: true,
  version: 1,
  talent_card_available: true,
  nominations: [
    {
      position_id: 'position-1',
      position_code: 'POS-0001',
      position_name: '示例岗位',
      readiness: 'READY_NOW',
      nomination_note: null,
    },
  ],
}

function responseJson(data: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers(),
    json: async () => data,
  }
}

function installAdministrationFetch() {
  let talent = managedTalent
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (url.includes('/import/excel/preview')) {
      return Promise.resolve(responseJson({
        preview_token: 'preview-token',
        file_sha256: 'file-hash',
        add_count: 1,
        update_count: 0,
        conflict_count: 0,
        error_count: 0,
      }))
    }
    if (url.includes('/import/excel/commit')) {
      return Promise.resolve(responseJson({
        status: 'COMMITTED',
        add_count: 1,
        update_count: 0,
        row_count: 1,
      }))
    }
    if (url.includes('/export/talent-cards/pdf')) {
      return Promise.resolve({
        ok: true,
        status: 200,
        headers: new Headers({
          'Content-Disposition': 'attachment; filename="talent-cards-2027.zip"',
        }),
        blob: async () => new Blob(['pdf-archive']),
        json: async () => ({}),
      })
    }
    if (url.includes('/export/meeting-dashboard/excel')) {
      return Promise.resolve({
        ok: true,
        status: 200,
        headers: new Headers({
          'Content-Disposition': 'attachment; filename="meeting-dashboard-export.xlsx"',
        }),
        blob: async () => new Blob(['meeting-workbook']),
        json: async () => ({}),
      })
    }
    if (url.includes('/export/excel')) {
      return Promise.resolve({
        ok: true,
        status: 200,
        headers: new Headers({
          'Content-Disposition': 'attachment; filename="spl-dashboard-export.xlsx"',
        }),
        blob: async () => new Blob(['workbook']),
        json: async () => ({}),
      })
    }
    if (url.endsWith('/talents') && init?.method === 'POST') {
      const payload = JSON.parse(String(init.body))
      talent = { ...talent, ...payload, id: 'talent-created', version: 1 }
      return Promise.resolve(responseJson(talent, 201))
    }
    if (url.endsWith('/talents/talent-1') && init?.method === 'PATCH') {
      const payload = JSON.parse(String(init.body))
      talent = { ...talent, ...payload, version: talent.version + 1 }
      return Promise.resolve(responseJson(talent))
    }
    if (url.endsWith('/talents/talent-created') && init?.method === 'DELETE') {
      return Promise.resolve(responseJson(undefined, 204))
    }
    if (url.includes('/talents?')) {
      return Promise.resolve(responseJson({
        items: [talent],
        total: 1,
        page: 1,
        page_size: 20,
        total_pages: 1,
      }))
    }
    return Promise.resolve(responseJson({}))
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function renderAdministration(hrAdmin = true) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  const auth = stateFor({
    id: 'user-1',
    display_name: '虚构管理用户',
    email: null,
    roles: hrAdmin ? ['HR_ADMIN'] : ['VIEWER'],
    position_ids: [],
    all_positions: hrAdmin,
    development_identity: false,
  })
  return render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={auth}>
        <MemoryRouter>
          <AdministrationPage />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('Administration', () => {
  it('仅 HR Admin 可以读取页面', async () => {
    const fetchMock = installAdministrationFetch()
    renderAdministration(false)

    expect(screen.getByLabelText('Administration access denied')).toBeInTheDocument()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('迁移后的上传流程会预览提交，并可下载包含最新提名的 Excel', async () => {
    const fetchMock = installAdministrationFetch()
    Object.defineProperty(URL, 'createObjectURL', {
      configurable: true,
      value: vi.fn(() => 'blob:spl-dashboard-export'),
    })
    Object.defineProperty(URL, 'revokeObjectURL', {
      configurable: true,
      value: vi.fn(),
    })
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    renderAdministration()

    await screen.findByText('示例人员甲')
    expect(screen.getByText('POS-0001 · Ready-Now')).toBeInTheDocument()
    const file = new File(['xlsx'], 'position&incumbent.xlsx', {
      type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    })
    fireEvent.change(screen.getByLabelText('Select position and incumbent Excel file'), {
      target: { files: [file] },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Upload and refresh' }))

    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input]) =>
        String(input).includes('/import/excel/commit'),
      )).toBe(true)
    })
    expect(await screen.findByText(/Import complete: 1 added/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Export Excel' }))
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input]) =>
        String(input).includes('/export/excel'),
      )).toBe(true)
    })
    expect(URL.createObjectURL).toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'Export meeting Excel' }))
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input]) =>
        String(input).includes('/export/meeting-dashboard/excel'),
      )).toBe(true)
    })
    expect(await screen.findByText('Meeting Excel download started.')).toBeInTheDocument()
  })

  it('支持人员新增、修改和受控删除', async () => {
    const fetchMock = installAdministrationFetch()
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    renderAdministration()

    await screen.findByText('示例人员甲')
    fireEvent.click(screen.getByRole('button', { name: 'Edit' }))
    fireEvent.change(screen.getByLabelText('Name'), {
      target: { value: '示例人员甲更新' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input, init]) =>
        String(input).endsWith('/talents/talent-1') && init?.method === 'PATCH',
      )).toBe(true)
    })

    fireEvent.click(screen.getByRole('button', { name: 'Add person' }))
    fireEvent.change(screen.getByLabelText('Internal reference'), {
      target: { value: 'emp-002' },
    })
    fireEvent.change(screen.getByLabelText('Name'), {
      target: { value: '示例人员乙' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Create person' }))

    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input, init]) =>
        String(input).endsWith('/talents') && init?.method === 'POST',
      )).toBe(true)
    })
    const createCall = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST' && String(init.body).includes('EMP-002'))
    expect(createCall).toBeDefined()

    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([input, init]) =>
        String(input).endsWith('/talents/talent-created') && init?.method === 'DELETE',
      )).toBe(true)
    })
  })
  it("exports one PDF per selected person from the current page", async () => {
    const fetchMock = installAdministrationFetch()
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: vi.fn(() => "blob:talent-card-pdfs"),
    })
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      value: vi.fn(),
    })
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined)
    renderAdministration()

    await screen.findByText("示例人员甲")
    fireEvent.click(screen.getByRole("checkbox", {
      name: "Select all available Talent Cards on this page",
    }))
    expect(screen.getByText("1 selected")).toBeInTheDocument()
    fireEvent.click(screen.getByRole("button", { name: "Export Talent Card PDFs" }))

    await waitFor(() => {
      const exportCall = fetchMock.mock.calls.find(([input]) =>
        String(input).includes("/export/talent-cards/pdf"),
      )
      expect(exportCall?.[1]?.method).toBe("POST")
      expect(JSON.parse(String(exportCall?.[1]?.body))).toEqual({
        talent_ids: ["talent-1"],
        year: 2027,
      })
    })
    expect(URL.createObjectURL).toHaveBeenCalled()
    expect(await screen.findByText(/one PDF for each selected person/)).toBeInTheDocument()
  })
})
