import { NavLink, Outlet } from 'react-router-dom'
import { useAppStore } from '../../store/useAppStore'
import styles from './AppShell.module.css'
import { useAuth } from '../../auth/authState'
import { oidcEnabled, signOut } from '../../auth/oidc'

export function AppShell() {
  const navigationExpanded = useAppStore((state) => state.navigationExpanded)
  const toggleNavigation = useAppStore((state) => state.toggleNavigation)
  const { user } = useAuth()

  return (
    <div className={styles.app}>
      <a className={styles.skipLink} href="#main-content">
        跳到主要内容
      </a>
      <header className={styles.header}>
        <NavLink className={styles.brand} to="/" aria-label="SPL Dashboard 首页">
          <span className={styles.brandMark}>SPL</span>
          {navigationExpanded && <span>Succession Dashboard</span>}
        </NavLink>
        <div className={styles.userActions}>
          <span>{user.display_name}</span>
          {oidcEnabled && <button type="button" onClick={() => void signOut()}>退出</button>}
          <button
            className={styles.navToggle}
            type="button"
            aria-expanded={navigationExpanded}
            onClick={toggleNavigation}
          >
            {navigationExpanded ? '收起导航' : '展开导航'}
          </button>
        </div>
      </header>
      <main id="main-content" className={styles.main} tabIndex={-1}>
        <Outlet />
      </main>
      <footer className={styles.footer}>Internal use · Engineering baseline</footer>
    </div>
  )
}
