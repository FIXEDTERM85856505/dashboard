import { ApiError, apiFileRequest, apiRequest } from './client'

export interface ExcelPreviewResponse {
  preview_token: string
  file_sha256: string
  add_count: number
  update_count: number
  conflict_count: number
  error_count: number
}

export interface ExcelCommitResponse {
  status: 'COMMITTED'
  add_count: number
  update_count: number
  row_count: number
}

export async function importPositionWorkbook(file: File) {
  const formData = new FormData()
  formData.append('file', file)
  const preview = await apiRequest<ExcelPreviewResponse>('/import/excel/preview', {
    method: 'POST',
    body: formData,
  })
  if (preview.conflict_count || preview.error_count) {
    throw new ApiError(
      409,
      'IMPORT_PREVIEW_HAS_ISSUES',
      '文件存在 ' + preview.conflict_count + ' 个冲突和 ' + preview.error_count + ' 个错误，未写入数据库。',
    )
  }
  return apiRequest<ExcelCommitResponse>('/import/excel/commit', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      preview_token: preview.preview_token,
      file_sha256: preview.file_sha256,
    }),
  })
}

export function exportLatestDashboardWorkbook() {
  return apiFileRequest('/export/excel', {
    headers: {
      Accept: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    },
  })
}

export function exportMeetingDashboardWorkbook() {
  return apiFileRequest('/export/meeting-dashboard/excel', {
    headers: {
      Accept: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    },
  })
}


export function exportTalentCardPdfs(talentIds: string[], year = 2027) {
  return apiFileRequest('/export/talent-cards/pdf', {
    method: 'POST',
    headers: {
      Accept: 'application/zip',
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ talent_ids: talentIds, year }),
  })
}

export function exportSuccessorPoolTalentCardPdfs(talentIds?: string[], year = 2027) {
  return apiFileRequest(`/export/successor-pool/talent-cards/pdf?year=${year}`, {
    method: 'POST',
    headers: {
      Accept: 'application/zip',
      ...(talentIds?.length ? { 'Content-Type': 'application/json' } : {}),
    },
    body: talentIds?.length ? JSON.stringify({ talent_ids: talentIds, year }) : undefined,
  })
}
