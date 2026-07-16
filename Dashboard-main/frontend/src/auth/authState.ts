import { createContext, useContext } from 'react'
import type { CurrentUser } from '../api/auth'

export interface AuthState {
  user: CurrentUser
  canEdit: boolean
  isHrAdmin: boolean
}

export const developmentUser: CurrentUser = {
  id: null,
  display_name: '本地开发用户',
  email: null,
  roles: ['HR_ADMIN'],
  position_ids: [],
  all_positions: true,
  development_identity: true,
}

export function stateFor(user: CurrentUser): AuthState {
  return {
    user,
    canEdit: user.roles.some((role) =>
      role === 'CALIBRATION_EDITOR' || role === 'HR_ADMIN'),
    isHrAdmin: user.roles.includes('HR_ADMIN'),
  }
}

export const AuthContext = createContext<AuthState>(stateFor(developmentUser))

export function useAuth(): AuthState {
  return useContext(AuthContext)
}
