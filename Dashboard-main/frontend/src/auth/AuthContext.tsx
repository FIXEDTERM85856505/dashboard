import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Outlet } from 'react-router-dom'
import { getCurrentUser } from '../api/auth'
import { ApiError } from '../api/client'
import { StatusPanel } from '../components/feedback/StatusPanel'
import { oidcConfigurationMissing, oidcEnabled, startSignIn } from './oidc'
import { AuthContext, developmentUser, stateFor } from './authState'

export function AuthProvider({ children }: { children?: ReactNode }) {
  const currentUserQuery = useQuery({
    queryKey: ['current-user'],
    queryFn: getCurrentUser,
    enabled: oidcEnabled,
    retry: false,
  })

  if (oidcConfigurationMissing) {
    return (
      <StatusPanel tone="error" label="企业登录配置缺失">
        当前环境未配置完整的企业 OIDC 登录参数，请联系系统管理员。
      </StatusPanel>
    )
  }

  if (!oidcEnabled) {
    return (
      <AuthContext.Provider value={stateFor(developmentUser)}>
        {children ?? <Outlet />}
      </AuthContext.Provider>
    )
  }

  if (currentUserQuery.isPending) {
    return <StatusPanel tone="neutral" label="正在验证身份">正在验证企业登录…</StatusPanel>
  }

  if (currentUserQuery.isError) {
    const authenticationRequired =
      currentUserQuery.error instanceof ApiError && currentUserQuery.error.status === 401
    return (
      <StatusPanel
        tone="error"
        label={authenticationRequired ? '需要企业登录' : '没有系统访问权限'}
      >
        <p>
          {authenticationRequired
            ? '请通过企业 SSO 登录后继续。'
            : '身份已验证，但当前账号未获得 SPL Dashboard 权限。'}
        </p>
        {authenticationRequired && (
          <button type="button" onClick={() => void startSignIn()}>
            企业 SSO 登录
          </button>
        )}
      </StatusPanel>
    )
  }

  return (
    <AuthContext.Provider value={stateFor(currentUserQuery.data)}>
      {children ?? <Outlet />}
    </AuthContext.Provider>
  )
}
