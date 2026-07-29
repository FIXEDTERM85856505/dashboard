import { NavLink, Outlet, useLocation } from 'react-router-dom'
import boschLogo from '../../assets/bosch-logo.svg'
import { useAuth } from '../../auth/authState'
import { oidcEnabled, signOut } from '../../auth/oidc'
import { useAppStore } from '../../store/useAppStore'
import { TalentCardDrawer } from '../../pages/TalentCardDrawer'
import styles from './AppShell.module.css'

type ShellIconName =
  | 'dashboard'
  | 'talent'
  | 'admin'
  | 'help'
  | 'bell'
  | 'back'
  | 'collapse'

function ShellIcon({ name }: { name: ShellIconName }) {
  const paths: Record<ShellIconName, string> = {
    dashboard: 'M4 4h6v6H4V4Zm10 0h6v6h-6V4ZM4 14h6v6H4v-6Zm10 0h6v6h-6v-6Z',
    talent: 'M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm7-1a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM2 21v-2a6 6 0 0 1 12 0v2H2Zm12.5 0v-2a7.4 7.4 0 0 0-1.2-4.1A5 5 0 0 1 22 18v3h-7.5Z',
    admin: 'M12 8.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7Zm9 4.7v-2.4l-2.3-.8a8 8 0 0 0-.7-1.7l1-2.2-1.7-1.7-2.2 1a8 8 0 0 0-1.7-.7L11.6 2H9.2l-.8 2.3a8 8 0 0 0-1.7.7l-2.2-1-1.7 1.7 1 2.2a8 8 0 0 0-.7 1.7L1 10.4v2.4l2.3.8a8 8 0 0 0 .7 1.7l-1 2.2 1.7 1.7 2.2-1a8 8 0 0 0 1.7.7l.8 2.3h2.4l.8-2.3a8 8 0 0 0 1.7-.7l2.2 1 1.7-1.7-1-2.2a8 8 0 0 0 .7-1.7l2.3-.8Z',
    help: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20Zm0-5.2v.2m-2.3-9a2.5 2.5 0 0 1 4.8 1c0 2-2.5 2.2-2.5 4',
    bell: 'M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9Zm-8 12h4',
    back: 'm15 5-7 7 7 7',
    collapse: 'm15 5-7 7 7 7',
  }
  const outlined =
    name === 'help' || name === 'bell' || name === 'back' || name === 'collapse'

  return (
    <svg className={styles.icon} viewBox="0 0 24 24" aria-hidden="true">
      <path
        d={paths[name]}
        fill={outlined ? 'none' : 'currentColor'}
        stroke={outlined ? 'currentColor' : 'none'}
        strokeWidth={outlined ? 1.8 : 0}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

export function AppShell() {
  const location = useLocation()
  const isDashboardTalentCard = /^\/positions\/[^/]+\/talents\/[^/]+\/talent-card$/.test(
    location.pathname,
  )
  const isSuccessorPoolTalentCard =
    location.pathname.startsWith('/talent-review/successors/')
    && location.pathname.endsWith('/talent-card')
  const isTalentReviewCard =
    /^\/talent-review\/positions\/[^/]+\/talents\/[^/]+\/talent-card$/.test(
      location.pathname,
    ) || isSuccessorPoolTalentCard
  const isTalentReview = location.pathname === '/talent-review' || isTalentReviewCard
  const isDashboard = location.pathname === '/' || isDashboardTalentCard
  const isDrawerTalentCard = isDashboardTalentCard || isSuccessorPoolTalentCard
  const navigationExpanded = useAppStore((state) => state.navigationExpanded)
  const toggleNavigation = useAppStore((state) => state.toggleNavigation)
  const { user, isHrAdmin } = useAuth()
  const initials =
    user.display_name
      .trim()
      .split(/\s+/)
      .map((part) => part.slice(0, 1))
      .join('')
      .slice(0, 2)
      .toUpperCase() || 'U'

  return (
    <div
      className={[
        styles.app,
        isDrawerTalentCard ? styles.talentCardApp : '',
        navigationExpanded ? '' : styles.navigationCollapsed,
      ]
        .filter(Boolean)
        .join(' ')}
    >
      <a className={styles.skipLink} href="#main-content">
        Skip to main content
      </a>
      <div className={styles.brandStripe} aria-hidden="true" />
      <header className={styles.header}>
        <div className={styles.headerStart}>
          {!isDashboard && (
            <NavLink
              className={styles.backButton}
              to="/"
              aria-label="Back to Position Dashboard"
            >
              <ShellIcon name="back" />
              <span>Back</span>
            </NavLink>
          )}
          <NavLink className={styles.brand} to="/" aria-label="BSCC Successor Planing Dashboard home">
            <img src={boschLogo} width="148" height="33" alt="Bosch" />
            <span className={styles.brandDivider} aria-hidden="true" />
            {isDashboard && !isDashboardTalentCard ? (
              <h1 className={styles.brandTitle}>BSCC Successor Planing Dashboard</h1>
            ) : (
              <span>BSCC Successor Planing Dashboard</span>
            )}
          </NavLink>
        </div>
        <div className={styles.userActions}>
          <span className={styles.headerIcon} title="Help">
            <ShellIcon name="help" />
          </span>
          <span className={styles.headerIcon} title="Notifications">
            <ShellIcon name="bell" />
          </span>
          <span className={styles.userAvatar} aria-hidden="true">
            {initials}
          </span>
          <span className={styles.userName}>{user.display_name}</span>
          {oidcEnabled && (
            <button className={styles.signOut} type="button" onClick={() => void signOut()}>
              Sign out
            </button>
          )}
          <button
            className={styles.navToggle}
            type="button"
            aria-expanded={navigationExpanded}
            onClick={toggleNavigation}
          >
            {navigationExpanded ? 'Collapse navigation' : 'Expand navigation'}
          </button>
        </div>
      </header>
      <aside className={styles.sidebar} aria-label="Main navigation">
        <nav className={styles.navigation}>
          <NavLink
            className={({ isActive }) =>
              [styles.navItem, isActive || isDashboard ? styles.activeNavItem : '']
                .filter(Boolean)
                .join(' ')
            }
            to="/"
            end
          >
            <ShellIcon name="dashboard" />
            <span className={styles.navLabel}>Position Dashboard</span>
          </NavLink>
          <NavLink
            className={({ isActive }) =>
              [styles.navItem, isActive || isTalentReview ? styles.activeNavItem : '']
                .filter(Boolean)
                .join(' ')
            }
            to="/talent-review"
            end
          >
            <ShellIcon name="talent" />
            <span className={styles.navLabel}>Talent Pool</span>
          </NavLink>
          {isHrAdmin ? (
            <NavLink
              className={({ isActive }) =>
                [styles.navItem, isActive ? styles.activeNavItem : '']
                  .filter(Boolean)
                  .join(' ')
              }
              to="/administration"
            >
              <ShellIcon name="admin" />
              <span className={styles.navLabel}>Administration</span>
            </NavLink>
          ) : (
            <span className={styles.navItem} aria-disabled="true">
              <ShellIcon name="admin" />
              <span className={styles.navLabel}>Administration</span>
            </span>
          )}
        </nav>
        <button
          className={styles.collapseButton}
          type="button"
          aria-expanded={navigationExpanded}
          onClick={toggleNavigation}
        >
          <ShellIcon name="collapse" />
          <span className={styles.navLabel}>Collapse</span>
        </button>
      </aside>
      <main
        id="main-content"
        className={[
          styles.main,
          isDashboard ? styles.dashboardMain : '',
          isDrawerTalentCard ? styles.talentCardMain : '',
        ]
          .filter(Boolean)
          .join(' ')}
        tabIndex={-1}
      >
        {isDrawerTalentCard ? (
          <>
            <div className={styles.talentCardBackground} inert>
              <Outlet />
            </div>
            <TalentCardDrawer
              closeTo={isSuccessorPoolTalentCard ? '/talent-review' : '/'}
              source={isSuccessorPoolTalentCard ? 'successor-pool' : 'position'}
            />
          </>
        ) : (
          <Outlet />
        )}
      </main>
    </div>
  )
}
