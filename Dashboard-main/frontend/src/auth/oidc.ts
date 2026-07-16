import { UserManager, WebStorageStateStore } from 'oidc-client-ts'

const authority = import.meta.env.VITE_OIDC_AUTHORITY?.trim()
const clientId = import.meta.env.VITE_OIDC_CLIENT_ID?.trim()
const redirectUri = import.meta.env.VITE_OIDC_REDIRECT_URI?.trim()
const scope = import.meta.env.VITE_OIDC_SCOPE?.trim() || 'openid profile email'

export interface OidcRuntimePolicyInput {
  appEnv?: string
  allowDevelopmentAuth?: string
  isDev: boolean
  authority?: string
  clientId?: string
  redirectUri?: string
}

export function resolveOidcRuntimePolicy(input: OidcRuntimePolicyInput) {
  const configuredValues = [input.authority, input.clientId, input.redirectUri]
    .map((value) => value?.trim() ?? '')
  const oidcEnabled = configuredValues.every(Boolean)
  const oidcPartiallyConfigured = configuredValues.some(Boolean) && !oidcEnabled
  const developmentAuthEnabled =
    input.isDev &&
    input.appEnv?.trim().toLowerCase() === 'development' &&
    input.allowDevelopmentAuth?.trim().toLowerCase() === 'true'

  return {
    oidcEnabled,
    oidcConfigurationMissing:
      oidcPartiallyConfigured || (!oidcEnabled && !developmentAuthEnabled),
  }
}

const runtimePolicy = resolveOidcRuntimePolicy({
  appEnv: import.meta.env.VITE_APP_ENV,
  allowDevelopmentAuth: import.meta.env.VITE_ALLOW_DEVELOPMENT_AUTH,
  isDev: import.meta.env.DEV,
  authority,
  clientId,
  redirectUri,
})

export const { oidcEnabled, oidcConfigurationMissing } = runtimePolicy

const userManager = oidcEnabled
  ? new UserManager({
      authority: authority!,
      client_id: clientId!,
      redirect_uri: redirectUri!,
      post_logout_redirect_uri: window.location.origin,
      response_type: 'code',
      scope,
      automaticSilentRenew: true,
      userStore: new WebStorageStateStore({ store: window.sessionStorage }),
    })
  : null

export async function getAccessToken(): Promise<string | null> {
  const user = await userManager?.getUser()
  return user && !user.expired ? user.access_token : null
}

export async function startSignIn(): Promise<void> {
  if (!userManager) {
    throw new Error('OIDC 未配置。')
  }
  await userManager.signinRedirect()
}

export async function completeSignIn(): Promise<void> {
  if (!userManager) {
    throw new Error('OIDC 未配置。')
  }
  await userManager.signinRedirectCallback()
}

export async function signOut(): Promise<void> {
  if (userManager) {
    await userManager.signoutRedirect()
  }
}
