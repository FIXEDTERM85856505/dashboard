import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  getPositions,
  type DashboardFilters,
  type PositionListItem,
} from '../api/dashboard'
import styles from './TalentReviewPage.module.css'

const PAGE_SIZE = 100
const EMPTY_FILTERS: DashboardFilters = {
  q: '',
  division: '',
  functionName: '',
  location: '',
  vacancyRisk: '',
}

type TalentCardSummary = PositionListItem & {
  incumbent_name: string
  incumbent_talent_id: string
}

function hasIncumbent(position: PositionListItem): position is TalentCardSummary {
  return Boolean(position.incumbent_name && position.incumbent_talent_id)
}

function optionKey(position: TalentCardSummary) {
  return `${position.id}:${position.incumbent_talent_id}`
}

export function TalentReviewPage() {
  const navigate = useNavigate()
  const [page, setPage] = useState(1)
  const [selectedKey, setSelectedKey] = useState('')
  const reviewQuery = useQuery({
    queryKey: ['talent-review-cards', page],
    queryFn: ({ signal }) => getPositions(EMPTY_FILTERS, page, PAGE_SIZE, signal),
    placeholderData: keepPreviousData,
  })
  const options = useMemo(
    () => (reviewQuery.data?.items.filter(hasIncumbent) ?? []).sort((left, right) =>
      left.incumbent_name.localeCompare(right.incumbent_name),
    ),
    [reviewQuery.data?.items],
  )
  const selected = options.find((position) => optionKey(position) === selectedKey)

  function openSelectedTalentCard() {
    if (!selected) {
      return
    }
    navigate(
      `/talent-review/positions/${selected.id}/talents/${selected.incumbent_talent_id}/talent-card?year=2027`,
    )
  }

  function changePage(nextPage: number) {
    setSelectedKey('')
    setPage(nextPage)
  }

  return (
    <div className={styles.workspace} aria-busy={reviewQuery.isFetching}>
      <header className={styles.pageHeader}>
        <div>
          <p className={styles.context}>Succession planning</p>
          <h1>Talent Review</h1>
          <p>从当前授权范围内选择一名在岗人员，打开完整的 Talent Calibration Record。</p>
        </div>
        <span className={styles.count}>{reviewQuery.data?.total ?? 0} positions in scope</span>
      </header>

      {reviewQuery.isPending ? (
        <div className={styles.state} role="status">正在加载人员列表…</div>
      ) : reviewQuery.isError ? (
        <div className={styles.state} role="alert">
          <p>无法加载人员列表。</p>
          <button type="button" onClick={() => void reviewQuery.refetch()}>重新加载</button>
        </div>
      ) : options.length === 0 ? (
        <div className={styles.state}>当前授权范围内没有可查看的在岗人员。</div>
      ) : (
        <>
          <section className={styles.selectorPanel} aria-labelledby="talent-selector-heading">
            <div className={styles.selectorIntro}>
              <h2 id="talent-selector-heading">选择人员</h2>
              <p>下拉选项保留岗位上下文，同一人员对应多个岗位时会分别显示。</p>
            </div>
            <div className={styles.selectorControls}>
              <label>
                <span>Talent Card</span>
                <select
                  aria-label="选择人员"
                  value={selectedKey}
                  onChange={(event) => setSelectedKey(event.target.value)}
                >
                  <option value="">请选择人员…</option>
                  {options.map((position) => (
                    <option key={optionKey(position)} value={optionKey(position)}>
                      {position.incumbent_name} · {position.position_code} · {position.position_name || '未命名岗位'}
                    </option>
                  ))}
                </select>
              </label>
              <button type="button" disabled={!selected} onClick={openSelectedTalentCard}>
                查看 Talent Calibration Record
              </button>
            </div>
            {selected && (
              <dl className={styles.selectionSummary}>
                <div><dt>Position</dt><dd>{selected.position_code}</dd></div>
                <div><dt>Division</dt><dd>{selected.division}</dd></div>
                <div><dt>Function</dt><dd>{selected.function_name || '—'}</dd></div>
                <div><dt>Location</dt><dd>{selected.location || '—'}</dd></div>
              </dl>
            )}
          </section>

          {reviewQuery.data && reviewQuery.data.total_pages > 1 && (
            <nav className={styles.pagination} aria-label="人员列表分页">
              <span>Page {reviewQuery.data.page} of {reviewQuery.data.total_pages}</span>
              <div>
                <button type="button" disabled={page <= 1} onClick={() => changePage(page - 1)}>上一页</button>
                <button
                  type="button"
                  disabled={page >= reviewQuery.data.total_pages}
                  onClick={() => changePage(page + 1)}
                >
                  下一页
                </button>
              </div>
            </nav>
          )}
        </>
      )}
    </div>
  )
}
