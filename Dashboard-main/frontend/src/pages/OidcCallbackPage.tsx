import { useEffect, useState } from 'react'
import { completeSignIn } from '../auth/oidc'
import { StatusPanel } from '../components/feedback/StatusPanel'

export function OidcCallbackPage() {
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    void completeSignIn()
      .then(() => window.location.replace('/'))
      .catch(() => setFailed(true))
  }, [])

  if (failed) {
    return (
      <StatusPanel tone="error" label="登录回调失败">
        企业登录未完成，请返回首页后重试。
      </StatusPanel>
    )
  }
  return (
    <StatusPanel tone="neutral" label="正在完成登录">
      正在完成企业登录…
    </StatusPanel>
  )
}
