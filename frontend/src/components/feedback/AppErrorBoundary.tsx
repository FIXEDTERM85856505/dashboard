import { Component, type ErrorInfo, type ReactNode } from 'react'
import styles from './Feedback.module.css'

interface Props {
  children: ReactNode
}

interface State {
  hasError: boolean
}

export class AppErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false }

  static getDerivedStateFromError(): State {
    return { hasError: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    if (import.meta.env.DEV) {
      console.error('应用渲染失败', error, info)
    }
  }

  render() {
    if (this.state.hasError) {
      return (
        <main className={styles.fullPage}>
          <div className={styles.panel} role="alert">
            <p className={styles.eyebrow}>Application error</p>
            <h1>页面暂时无法显示</h1>
            <p>请刷新页面重试；如果问题持续存在，请联系系统支持人员。</p>
          </div>
        </main>
      )
    }

    return this.props.children
  }
}
