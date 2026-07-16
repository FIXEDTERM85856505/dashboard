import { Link } from 'react-router-dom'
import styles from './Pages.module.css'

export function NotFoundPage() {
  return (
    <div className={styles.notFound}>
      <p className={styles.eyebrow}>404</p>
      <h1>页面不存在</h1>
      <p>请检查地址，或返回 Dashboard 继续。</p>
      <Link className={styles.link} to="/">
        返回 Dashboard
      </Link>
    </div>
  )
}
