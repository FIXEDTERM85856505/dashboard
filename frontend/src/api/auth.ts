import { apiRequest } from './client'

export type UserRole =
  | 'VIEWER'
  | 'CALIBRATION_EDITOR'
  | 'HR_ADMIN'
  | 'SYSTEM_ADMIN'

export interface CurrentUser {
  id: string | null
  display_name: string
  email: string | null
  roles: UserRole[]
  position_ids: string[]
  all_positions: boolean
  development_identity: boolean
}

export function getCurrentUser(): Promise<CurrentUser> {
  return apiRequest<CurrentUser>('/auth/me')
}
