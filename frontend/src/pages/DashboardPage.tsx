import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  getDashboardSummary,
  getPositions,
  type DashboardFilters,
} from '../api/dashboard'
import { NominationEditor } from '../components/nomination/NominationEditor'
import { useAuth } from '../auth/authState'
import { useDebouncedValue } from '../hooks/useDebouncedValue'
import styles from './DashboardPage.module.css'

const PAGE_SIZE = 25

const EMPTY_FILTERS: DashboardFilters = {
  q: '',
  division: '',
  functionName: '',
  location: '',
  vacancyRisk: '',
}

function uniqueFilterOptions(values: Array<string | null | undefined>) {
  return Array.from(
    new Set(values.filter((value): value is string => Boolean(value?.trim()))),
  ).sort((left, right) => left.localeCompare(right))
}

export function DashboardPage() {
  const { canEdit } = useAuth()
  const queryClient = useQueryClient()
  const [filters, setFilters] = useState<DashboardFilters>(EMPTY_FILTERS)
  const [page, setPage] = useState(1)
  const [incumbentMenuOpen, setIncumbentMenuOpen] = useState(false)
  const [incumbentActiveIndex, setIncumbentActiveIndex] = useState(0)
  const debouncedFilters = useDebouncedValue(filters, 350)
  useEffect(() => {
    setPage(1)
  }, [debouncedFilters])

  const summaryQuery = useQuery({
    queryKey: ['dashboard-summary', debouncedFilters],
    queryFn: ({ signal }) => getDashboardSummary(debouncedFilters, signal),
    placeholderData: keepPreviousData,
  })
  const positionsQuery = useQuery({
    queryKey: ['positions', debouncedFilters, page],
    queryFn: ({ signal }) => getPositions(debouncedFilters, page, PAGE_SIZE, signal),
    placeholderData: keepPreviousData,
  })

  const hasError = summaryQuery.isError || positionsQuery.isError
  const isRefreshing = summaryQuery.isFetching || positionsQuery.isFetching
  const summary = summaryQuery.data
  const positions = positionsQuery.data
  const divisionOptions = useMemo(
    () => uniqueFilterOptions(positions?.items.map((position) => position.division) ?? []),
    [positions],
  )
  const functionOptions = useMemo(
    () => uniqueFilterOptions(positions?.items.map((position) => position.function_name) ?? []),
    [positions],
  )
  const locationOptions = useMemo(
    () => uniqueFilterOptions(positions?.items.map((position) => position.location) ?? []),
    [positions],
  )
  const incumbentOptions = useMemo(() => {
    const options = new Map<string, string>()
    positions?.items.forEach((position) => {
      if (position.incumbent_name) {
        options.set(
          position.incumbent_name,
          [position.position_code, position.division, position.location]
            .filter(Boolean)
            .join(' · '),
        )
      }
    })
    return Array.from(options, ([name, context]) => ({ name, context })).sort((a, b) =>
      a.name.localeCompare(b.name),
    )
  }, [positions])
  const visibleIncumbentOptions = useMemo(() => {
    const query = filters.q.trim().toLocaleLowerCase()
    if (!query) {
      return incumbentOptions
    }
    return incumbentOptions.filter((option) =>
      [option.name, option.context].join(' ').toLocaleLowerCase().includes(query),
    )
  }, [filters.q, incumbentOptions])
  const incumbentListboxId = 'incumbent-filter-options'

  useEffect(() => {
    setIncumbentActiveIndex(0)
  }, [filters.q, visibleIncumbentOptions.length])

  function chooseIncumbent(name: string) {
    updateFilter('q', name)
    setIncumbentMenuOpen(false)
  }

  function updateFilter<Key extends keyof DashboardFilters>(
    key: Key,
    value: DashboardFilters[Key],
  ) {
    setFilters((current) => ({ ...current, [key]: value }))
  }

  function retry() {
    void summaryQuery.refetch()
    void positionsQuery.refetch()
  }

  const refreshNominations = useCallback(async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['positions'] }),
      queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] }),
    ])
  }, [queryClient])

  return (
    <div className={styles.workspace} aria-busy={isRefreshing}>
      <header className={styles.pageHeader}>
        <div>
          <h1>Position Dashboard</h1>
          <p className={styles.scope}>当前视图展示有效岗位，并支持维护三个成熟度阶段的提名。</p>
        </div>
        <div className={styles.refreshState} aria-live="polite">
          <span className={isRefreshing ? styles.pulse : styles.steady} aria-hidden="true" />
          {isRefreshing ? '正在更新' : '数据已同步'}
        </div>
      </header>

      <section className={styles.metricsSection} aria-labelledby="coverage-heading">
        <div className={styles.sectionHeading}>
          <h2 id="coverage-heading">Coverage overview</h2>
          <span>{summary?.total_positions ?? 0} positions in scope</span>
        </div>
        <dl className={styles.metrics}>
          <div>
            <dt>Total positions</dt>
            <dd>{summary?.total_positions ?? '—'}</dd>
          </div>
          <div>
            <dt>Ready-now covered</dt>
            <dd>{summary?.ready_now_covered ?? '—'}</dd>
          </div>
          <div>
            <dt>2–3 years covered</dt>
            <dd>{summary?.ready_2_3_covered ?? '—'}</dd>
          </div>
          <div>
            <dt>3 years+ covered</dt>
            <dd>{summary?.ready_3_plus_covered ?? '—'}</dd>
          </div>
          <div>
            <dt>Risk positions</dt>
            <dd>{summary?.risk_positions ?? '—'}</dd>
          </div>
          <div>
            <dt>Cross-GB covered</dt>
            <dd>{summary?.cross_gb_covered ?? '—'}</dd>
          </div>
        </dl>
      </section>

      <section className={styles.positionsSection} aria-labelledby="positions-heading">
        <div className={styles.sectionHeading}>
          <div>
            <h2 id="positions-heading">Positions</h2>
            <span>{positions ? `${positions.total} matching results` : 'Loading results'}</span>
          </div>
          <button
            className={styles.clearButton}
            type="button"
            onClick={() => setFilters(EMPTY_FILTERS)}
            disabled={Object.values(filters).every((value) => value === '')}
          >
            清除筛选
          </button>
        </div>

        <fieldset className={styles.filters}>
          <legend>筛选岗位</legend>
          <label className={styles.searchField}>
            <span>岗位 / 在岗人员</span>
            <div
              className={styles.searchCombobox}
              onBlur={(event) => {
                if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
                  setIncumbentMenuOpen(false)
                }
              }}
            >
              <input
                type="search"
                role="combobox"
                aria-label="搜索岗位或在岗人员"
                aria-autocomplete="list"
                aria-expanded={incumbentMenuOpen && visibleIncumbentOptions.length > 0}
                aria-controls={incumbentListboxId}
                aria-activedescendant={
                  incumbentMenuOpen && visibleIncumbentOptions.length > 0
                    ? `${incumbentListboxId}-${incumbentActiveIndex}`
                    : undefined
                }
                value={filters.q}
                maxLength={160}
                autoComplete="off"
                placeholder="输入姓名、岗位编码或岗位名称"
                onChange={(event) => {
                  updateFilter('q', event.target.value)
                  setIncumbentMenuOpen(true)
                }}
                onFocus={() => setIncumbentMenuOpen(visibleIncumbentOptions.length > 0)}
                onKeyDown={(event) => {
                  if (event.key === 'Escape') {
                    setIncumbentMenuOpen(false)
                  } else if (event.key === 'ArrowDown') {
                    event.preventDefault()
                    setIncumbentMenuOpen(true)
                    setIncumbentActiveIndex((current) =>
                      Math.min(visibleIncumbentOptions.length - 1, current + 1),
                    )
                  } else if (event.key === 'ArrowUp') {
                    event.preventDefault()
                    setIncumbentMenuOpen(true)
                    setIncumbentActiveIndex((current) => Math.max(0, current - 1))
                  } else if (
                    event.key === 'Enter' &&
                    incumbentMenuOpen &&
                    visibleIncumbentOptions[incumbentActiveIndex]
                  ) {
                    event.preventDefault()
                    chooseIncumbent(visibleIncumbentOptions[incumbentActiveIndex].name)
                  }
                }}
              />
              {incumbentMenuOpen && visibleIncumbentOptions.length > 0 && (
                <ul
                  id={incumbentListboxId}
                  className={styles.searchOptions}
                  role="listbox"
                  aria-label="在岗人员建议"
                >
                  {visibleIncumbentOptions.map((option, index) => (
                    <li key={option.name}>
                      <button
                        id={`${incumbentListboxId}-${index}`}
                        type="button"
                        role="option"
                        aria-selected={index === incumbentActiveIndex}
                        className={index === incumbentActiveIndex ? styles.activeOption : undefined}
                        onMouseDown={(event) => event.preventDefault()}
                        onMouseEnter={() => setIncumbentActiveIndex(index)}
                        onClick={() => chooseIncumbent(option.name)}
                      >
                        <strong>{option.name}</strong>
                        <span>{option.context}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </label>
          <label>
            <span>Division</span>
            <select
              value={filters.division}
              onChange={(event) => updateFilter('division', event.target.value)}
            >
              <option value="">全部 Division</option>
              {divisionOptions.map((option) => (
                <option key={option} value={option}>{option}</option>
              ))}
            </select>
          </label>
          <label>
            <span>Function</span>
            <select
              value={filters.functionName}
              onChange={(event) => updateFilter('functionName', event.target.value)}
            >
              <option value="">全部 Function</option>
              {functionOptions.map((option) => (
                <option key={option} value={option}>{option}</option>
              ))}
            </select>
          </label>
          <label>
            <span>Location</span>
            <select
              value={filters.location}
              onChange={(event) => updateFilter('location', event.target.value)}
            >
              <option value="">全部 Location</option>
              {locationOptions.map((option) => (
                <option key={option} value={option}>{option}</option>
              ))}
            </select>
          </label>
          <label>
            <span>Vacancy risk</span>
            <select
              value={filters.vacancyRisk}
              onChange={(event) =>
                updateFilter(
                  'vacancyRisk',
                  event.target.value as DashboardFilters['vacancyRisk'],
                )
              }
            >
              <option value="">全部</option>
              <option value="true">Risk only</option>
              <option value="false">No risk</option>
            </select>
          </label>
        </fieldset>

        {hasError && (
          <div className={styles.errorBanner} role="alert">
            <div>
              <strong>岗位数据暂时无法更新</strong>
              <p>已保留最近一次有效结果。请检查服务状态后重试。</p>
            </div>
            <button type="button" onClick={retry}>
              重新加载
            </button>
          </div>
        )}

        {!positions && !hasError && (
          <div className={styles.loadingState} role="status">
            正在加载岗位数据…
          </div>
        )}

        {positions && positions.items.length === 0 && (
          <div className={styles.emptyState}>
            <strong>没有匹配的岗位</strong>
            <p>调整关键词或组织筛选条件后再试。</p>
          </div>
        )}

        {positions && positions.items.length > 0 && (
          <div className={styles.tableViewport} tabIndex={0} aria-label="岗位概览表格">
            <table>
              <caption>岗位及三个成熟度阶段的提名概况</caption>
              <thead>
                <tr>
                  <th scope="col">Division</th>
                  <th scope="col">Function</th>
                  <th scope="col">Position</th>
                  <th scope="col">Location</th>
                  <th scope="col">Incumbent</th>
                  <th scope="col">Risk position</th>
                  <th scope="col">Ready-now</th>
                  <th scope="col">2–3 years</th>
                  <th scope="col">3 years+</th>
                  <th scope="col">Reminder</th>
                </tr>
              </thead>
              <tbody>
                {positions.items.map((position) => (
                  <tr key={position.id}>
                    <td>{position.division}</td>
                    <td>{position.function_name || '—'}</td>
                    <td className={styles.positionCell}>
                      <strong>{position.position_code}</strong>
                      {position.position_name && <span>{position.position_name}</span>}
                    </td>
                    <td>{position.location || '—'}</td>
                    <td>
                      {position.incumbent_name && position.incumbent_talent_id ? (
                        <Link
                          className={styles.incumbentLink}
                          to={`/positions/${position.id}/talents/${position.incumbent_talent_id}/talent-card?year=2027`}
                        >
                          {position.incumbent_name}
                        </Link>
                      ) : (
                        position.incumbent_name || 'Vacant'
                      )}
                    </td>
                    <td>
                      <span
                        className={
                          position.vacancy_risk ? styles.riskBadge : styles.normalBadge
                        }
                      >
                        {position.vacancy_risk ? 'Risk' : 'No risk'}
                      </span>
                    </td>
                    <td>
                      <NominationEditor
                        positionId={position.id}
                        readiness="READY_NOW"
                        label="Ready-now"
                        nominations={position.nominations.ready_now}
                        onChanged={refreshNominations}
                        readOnly={!canEdit}
                      />
                    </td>
                    <td>
                      <NominationEditor
                        positionId={position.id}
                        readiness="READY_2_3_YEARS"
                        label="2–3 years"
                        nominations={position.nominations.ready_2_3_years}
                        onChanged={refreshNominations}
                        readOnly={!canEdit}
                      />
                    </td>
                    <td>
                      <NominationEditor
                        positionId={position.id}
                        readiness="READY_3_PLUS_YEARS"
                        label="3 years+"
                        nominations={position.nominations.ready_3_plus_years}
                        onChanged={refreshNominations}
                        readOnly={!canEdit}
                      />
                    </td>
                    <td>
                      {position.reminders.length === 0 ? (
                        <span className={styles.ruleMeet}>All rules meet</span>
                      ) : (
                        <ul className={styles.reminderList}>
                          {position.reminders.map((reminder) => (
                            <li key={reminder.code} className={styles[`${reminder.severity}Reminder`]}>
                              <strong>{reminder.code}</strong>
                              <span>{reminder.message}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {positions && positions.total_pages > 0 && (
          <nav className={styles.pagination} aria-label="岗位分页">
            <span>
              Page {positions.page} of {positions.total_pages}
            </span>
            <div>
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((current) => Math.max(1, current - 1))}
              >
                上一页
              </button>
              <button
                type="button"
                disabled={page >= positions.total_pages}
                onClick={() => setPage((current) => current + 1)}
              >
                下一页
              </button>
            </div>
          </nav>
        )}
      </section>
    </div>
  )
}
