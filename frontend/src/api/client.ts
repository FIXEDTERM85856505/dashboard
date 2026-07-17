import { getAccessToken, oidcEnabled } from '../auth/oidc'

export interface ApiErrorPayload {
  error?: {
    code?: string
    message?: string
  }
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || '/api/v1'

async function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  const accessToken = oidcEnabled ? await getAccessToken() : null
  const response = await fetch(`${apiBaseUrl}${path}`, {
    ...init,
    headers: {
      Accept: 'application/json',
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      ...init?.headers,
    },
  })

  if (!response.ok) {
    const payload = (await response.json().catch(() => ({}))) as ApiErrorPayload
    throw new ApiError(
      response.status,
      payload.error?.code || 'REQUEST_FAILED',
      payload.error?.message || '请求失败，请稍后重试。',
    )
  }

  return response
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(path, init)

  if (response.status === 204) {
    return undefined as T
  }

  return response.json() as Promise<T>
}

export interface ApiFileResponse {
  blob: Blob
  filename: string | null
}

export async function apiFileRequest(
  path: string,
  init?: RequestInit,
): Promise<ApiFileResponse> {
  const response = await apiFetch(path, init)
  const disposition = response.headers.get('Content-Disposition')
  const filenameMatch = disposition?.match(/filename="?([^";]+)"?/i)
  return {
    blob: await response.blob(),
    filename: filenameMatch?.[1] ?? null,
  }
}
