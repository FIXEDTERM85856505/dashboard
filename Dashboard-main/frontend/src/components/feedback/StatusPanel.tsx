import type { ReactNode } from 'react'
import styles from './Feedback.module.css'

interface StatusPanelProps {
  tone: 'neutral' | 'success' | 'error'
  label: string
  children: ReactNode
}

export function StatusPanel({ tone, label, children }: StatusPanelProps) {
  return (
    <section className={`${styles.status} ${styles[tone]}`} aria-label={label}>
      <span className={styles.statusDot} aria-hidden="true" />
      <div>{children}</div>
    </section>
  )
}
