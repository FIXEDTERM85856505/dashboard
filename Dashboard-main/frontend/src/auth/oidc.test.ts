import { describe, expect, it } from 'vitest'
import { resolveOidcRuntimePolicy } from './oidc'

describe('OIDC 运行环境门禁', () => {
  it('仅在显式开发模式和显式开关同时满足时允许本地身份', () => {
    expect(
      resolveOidcRuntimePolicy({
        isDev: true,
        appEnv: 'development',
        allowDevelopmentAuth: 'true',
      }),
    ).toEqual({ oidcEnabled: false, oidcConfigurationMissing: false })

    for (const input of [
      { isDev: true, appEnv: undefined, allowDevelopmentAuth: 'true' },
      { isDev: true, appEnv: 'development', allowDevelopmentAuth: undefined },
      { isDev: false, appEnv: 'development', allowDevelopmentAuth: 'true' },
      { isDev: true, appEnv: 'production', allowDevelopmentAuth: 'true' },
    ]) {
      expect(resolveOidcRuntimePolicy(input).oidcConfigurationMissing).toBe(true)
    }
  })

  it('完整 OIDC 配置启用企业登录，部分配置始终拒绝降级', () => {
    expect(
      resolveOidcRuntimePolicy({
        isDev: false,
        appEnv: 'production',
        authority: 'https://login.example.test',
        clientId: 'spl-dashboard',
        redirectUri: 'https://dashboard.example.test/auth/callback',
      }),
    ).toEqual({ oidcEnabled: true, oidcConfigurationMissing: false })

    expect(
      resolveOidcRuntimePolicy({
        isDev: true,
        appEnv: 'development',
        allowDevelopmentAuth: 'true',
        authority: 'https://login.example.test',
      }).oidcConfigurationMissing,
    ).toBe(true)
  })
})
