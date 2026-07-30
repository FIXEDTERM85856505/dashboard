import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/authState'
import {
  exportSuccessorPoolTalentCardPdfs,
  importPositionWorkbook,
} from '../api/dataTransfer'
import { getSuccessorPoolTalents, type SuccessorPoolTalent } from '../api/talents'
import styles from './TalentReviewPage.module.css'

const TALENT_CARD_SELECTION_KEY = 'spl-dashboard.talent-card-selection'
const TALENT_CARD_PAGE_KEY = 'spl-dashboard.talent-card-page'
const TALENT_POOL_READINESS_FILTERS_KEY = 'spl-dashboard.talent-pool-readiness-filters'
const TALENT_POOL_CROSS_GB_FILTER_KEY = 'spl-dashboard.talent-pool-cross-gb-filter'
const TALENT_POOL_CROSS_FUNCTION_FILTER_KEY = 'spl-dashboard.talent-pool-cross-function-filter'

type SuccessorReadiness = Exclude<SuccessorPoolTalent['readiness_level'], null>
type TalentPoolCrossFilter = 'ALL' | 'YES' | 'NO'

const READINESS_OPTIONS: Array<{ value: SuccessorReadiness; label: string }> = [
  { value: 'READY_NOW', label: 'Ready-Now' },
  { value: 'READY_2_3_YEARS', label: '2–3 yrs ready' },
  { value: 'READY_3_PLUS_YEARS', label: '3yrs+ ready' },
]
type TalentCardSummary = SuccessorPoolTalent & {
  id: string
  position_code: string
  position_name: string | null
  division: string
  function_name: string | null
  location: string | null
  incumbent_name: string
  incumbent_talent_id: string
}

function storedValue(key: string, fallback = '') {
  try {
    return window.sessionStorage.getItem(key) || fallback
  } catch {
    return fallback
  }
}

function storeValue(key: string, value: string) {
  try {
    window.sessionStorage.setItem(key, value)
  } catch {
    // 浏览器禁用会话存储时仍保留当前页面内的筛选状态。
  }
}

function storedReadinessFilters(): SuccessorReadiness[] {
  return storedValue(TALENT_POOL_READINESS_FILTERS_KEY)
    .split(',')
    .filter((value): value is SuccessorReadiness => (
      READINESS_OPTIONS.some((option) => option.value === value)
    ))
}

function storedCrossFilter(key: string): TalentPoolCrossFilter {
  const value = storedValue(key, 'ALL')
  return value === 'YES' || value === 'NO' ? value : 'ALL'
}

function optionKey(talent: TalentCardSummary) {
  return talent.id
}

export function TalentReviewPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { isHrAdmin } = useAuth()
  const refreshInputRef = useRef<HTMLInputElement>(null)
  const [page, setPage] = useState(() => Number(storedValue(TALENT_CARD_PAGE_KEY, '1')) || 1)
  const [selectedKey, setSelectedKey] = useState(() => storedValue(TALENT_CARD_SELECTION_KEY))
  const [searchText, setSearchText] = useState('')
  const [menuOpen, setMenuOpen] = useState(false)
  const [activeIndex, setActiveIndex] = useState(0)
  const [readinessFilters, setReadinessFilters] = useState<SuccessorReadiness[]>(
    storedReadinessFilters,
  )
  const [crossGbFilter, setCrossGbFilter] = useState<TalentPoolCrossFilter>(
    () => storedCrossFilter(TALENT_POOL_CROSS_GB_FILTER_KEY),
  )
  const [crossFunctionFilter, setCrossFunctionFilter] = useState<TalentPoolCrossFilter>(
    () => storedCrossFilter(TALENT_POOL_CROSS_FUNCTION_FILTER_KEY),
  )
  const reviewQuery = useQuery({
    queryKey: ['successor-pool-review-talents'],
    queryFn: async ({ signal }) => {
      const talents = await getSuccessorPoolTalents(signal)
      return {
        items: talents.map((talent) => ({
          ...talent,
          id: talent.id,
          position_code: talent.successor_no,
          position_name: null,
          division: '',
          function_name: talent.function_name,
          location: null,
          incumbent_name: talent.display_name,
          incumbent_talent_id: talent.id,
        })),
        total: talents.length,
        page: 1,
        total_pages: 1,
      }
    },
  })
  const talentCardExportMutation = useMutation({
    mutationFn: (talentIds?: string[]) => exportSuccessorPoolTalentCardPdfs(talentIds),
    onSuccess: ({ blob, filename }) => {
      const objectUrl = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = objectUrl
      link.download = filename || 'successor-pool-talent-cards-2027.zip'
      document.body.append(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(objectUrl)
    },
  })
  const refreshMutation = useMutation({
    mutationFn: (file: File) => importPositionWorkbook(file),
    onSuccess: async () => {
      window.sessionStorage.removeItem(TALENT_CARD_SELECTION_KEY)
      setSelectedKey('')
      setSearchText('')
      setMenuOpen(false)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['successor-pool-talents'] }),
        queryClient.invalidateQueries({ queryKey: ['successor-pool-review-talents'] }),
        queryClient.invalidateQueries({ queryKey: ['positions'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] }),
        queryClient.invalidateQueries({ queryKey: ['talent-card-detail'] }),
        queryClient.invalidateQueries({ queryKey: ['calibration-detail'] }),
      ])
    },
  })

  const options = useMemo(
    () => (reviewQuery.data?.items ?? []).sort((left, right) =>
      left.incumbent_name.localeCompare(right.incumbent_name),
    ),
    [reviewQuery.data?.items],
  )
  const selected = options.find((position) => optionKey(position) === selectedKey)
  const filteredPoolTalents = useMemo(
    () => options.filter((talent) =>
      (!readinessFilters.length || (talent.readiness_level !== null && readinessFilters.includes(talent.readiness_level)))
      && (crossGbFilter === 'ALL' || talent.cross_gb === (crossGbFilter === 'YES'))
      && (crossFunctionFilter === 'ALL' || talent.cross_function === (crossFunctionFilter === 'YES')),
    ),
    [crossFunctionFilter, crossGbFilter, options, readinessFilters],
  )
  const visibleOptions = useMemo(() => {
    if (selected) {
      return [selected]
    }
    const query = searchText.trim().toLocaleLowerCase()
    if (!query) {
      return options
    }
    return options.filter((position) =>
      [
        position.incumbent_name,
        position.position_code,
        position.position_name,
        position.division,
        position.function_name,
        position.location,
      ]
        .filter(Boolean)
        .join(' ')
        .toLocaleLowerCase()
        .includes(query),
    )
  }, [options, searchText, selected])
  const listboxId = 'talent-review-options'

  useEffect(() => {
    if (selected) {
      setSearchText([selected.incumbent_name, selected.position_code, selected.position_name || 'Unnamed position'].join(' · '))
    }
  }, [selected])

  useEffect(() => {
    setActiveIndex(0)
  }, [searchText, visibleOptions.length])

  useEffect(() => {
    storeValue(TALENT_POOL_READINESS_FILTERS_KEY, readinessFilters.join(','))
  }, [readinessFilters])

  useEffect(() => {
    storeValue(TALENT_POOL_CROSS_GB_FILTER_KEY, crossGbFilter)
  }, [crossGbFilter])

  useEffect(() => {
    storeValue(TALENT_POOL_CROSS_FUNCTION_FILTER_KEY, crossFunctionFilter)
  }, [crossFunctionFilter])

  function formatOption(position: TalentCardSummary) {
    return `${position.incumbent_name} · ${position.position_code} · ${position.position_name || 'Unnamed position'}`
  }

  function selectTalent(position: TalentCardSummary) {
    const key = optionKey(position)
    window.sessionStorage.setItem(TALENT_CARD_SELECTION_KEY, key)
    setSelectedKey(key)
    setSearchText(formatOption(position))
    setMenuOpen(false)
  }

  function openSelectedTalentCard() {
    if (!selected) {
      return
    }
    navigate(
      `/talent-review/successors/${selected.incumbent_talent_id}/talent-card?year=2027`,
    )
  }

  function refreshFromWorkbook(file: File | null) {
    if (file) {
      refreshMutation.mutate(file)
    }
  }

  function toggleReadinessFilter(value: SuccessorReadiness) {
    setReadinessFilters((current) => (
      current.includes(value)
        ? current.filter((selectedValue) => selectedValue !== value)
        : [...current, value]
    ))
  }

  function changePage(nextPage: number) {
    window.sessionStorage.setItem(TALENT_CARD_PAGE_KEY, String(nextPage))
    window.sessionStorage.removeItem(TALENT_CARD_SELECTION_KEY)
    setSelectedKey('')
    setSearchText('')
    setMenuOpen(false)
    setPage(nextPage)
  }

  return (
    <div className={styles.workspace} aria-busy={reviewQuery.isFetching}>
      <header className={styles.pageHeader}>
        <div>
          <p className={styles.context}>Succession planning</p>
          <h1>Talent Pool</h1>
          <p>Select a Talent Card from the Successor Pool to view its imported information.</p>
        </div>
        <div className={styles.headerActions}>
          {isHrAdmin && (
            <>
              <input
                ref={refreshInputRef}
                className={styles.fileInput}
                type="file"
                accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                aria-label="Refresh Talent Pool from Excel"
                onChange={(event) => {
                  refreshFromWorkbook(event.target.files?.[0] ?? null)
                  event.target.value = ''
                }}
              />
              <button
                className={styles.refreshButton}
                type="button"
                disabled={refreshMutation.isPending}
                onClick={() => refreshInputRef.current?.click()}
              >
                {refreshMutation.isPending ? 'Refreshing…' : 'Refresh from Excel'}
              </button>
              <button
                className={styles.exportAllButton}
                type="button"
                disabled={!selected || talentCardExportMutation.isPending}
                onClick={() => selected && talentCardExportMutation.mutate([selected.incumbent_talent_id])}
              >
                Export selected Talent Card
              </button>
              <button
              className={styles.exportAllButton}
              type="button"
              disabled={talentCardExportMutation.isPending || reviewQuery.isPending}
              onClick={() => talentCardExportMutation.mutate(undefined)}
            >
              {talentCardExportMutation.isPending ? 'Preparing Talent Cards…' : 'Export all Talent Cards'}
            </button>
            </>
          )}
          <span className={styles.count}>{reviewQuery.data?.total ?? 0} Talent Cards</span>
        </div>
      </header>

      {talentCardExportMutation.isError && (
        <p className={styles.exportError} role="alert">
          Unable to export Talent Cards. Please try again.
        </p>
      )}
      {refreshMutation.isSuccess && (
        <p className={styles.refreshSuccess} role="status">
          Talent Pool refreshed: {refreshMutation.data.row_count} rows processed.
        </p>
      )}
      {refreshMutation.isError && (
        <p className={styles.refreshError} role="alert">
          Excel refresh failed. Existing Talent Pool data is unchanged.
        </p>
      )}

      {reviewQuery.isPending ? (
        <div className={styles.state} role="status">Loading Talent Cards…</div>
      ) : reviewQuery.isError ? (
        <div className={styles.state} role="alert">
          <p>Unable to load Talent Cards.</p>
          <button type="button" onClick={() => void reviewQuery.refetch()}>Retry</button>
        </div>
      ) : options.length === 0 ? (
        <div className={styles.state}>No Successor Pool Talent Cards are available.</div>
      ) : (
        <>
          <section className={styles.selectorPanel} aria-labelledby="talent-selector-heading">
            <div className={styles.selectorIntro}>
              <h2 id="talent-selector-heading">Select Talent Card</h2>
              <p>Each option retains its position context; the same person is listed separately for multiple positions.</p>
            </div>
            <div className={styles.selectorControls}>
              <label>
                <span>Talent Card</span>
                <div
                  className={styles.combobox}
                  onBlur={(event) => {
                    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
                      setMenuOpen(false)
                    }
                  }}
                >
                  <input
                    type="search"
                    role="combobox"
                    aria-label="Select Talent Card"
                    aria-autocomplete="list"
                    aria-expanded={menuOpen && visibleOptions.length > 0}
                    aria-controls={listboxId}
                    aria-activedescendant={
                      menuOpen && visibleOptions.length > 0
                        ? `${listboxId}-${activeIndex}`
                        : undefined
                    }
                    value={searchText}
                    autoComplete="off"
                    placeholder="Select Talent Card…"
                    onChange={(event) => {
                      window.sessionStorage.removeItem(TALENT_CARD_SELECTION_KEY)
                      setSelectedKey('')
                      setSearchText(event.target.value)
                      setMenuOpen(true)
                    }}
                    onFocus={() => setMenuOpen(visibleOptions.length > 0)}
                    onKeyDown={(event) => {
                      if (event.key === 'Escape') {
                        setMenuOpen(false)
                      } else if (event.key === 'ArrowDown' && visibleOptions.length > 0) {
                        event.preventDefault()
                        setMenuOpen(true)
                        setActiveIndex((current) =>
                          Math.min(visibleOptions.length - 1, current + 1),
                        )
                      } else if (event.key === 'ArrowUp' && visibleOptions.length > 0) {
                        event.preventDefault()
                        setMenuOpen(true)
                        setActiveIndex((current) => Math.max(0, current - 1))
                      } else if (
                        event.key === 'Enter' &&
                        menuOpen &&
                        visibleOptions[activeIndex]
                      ) {
                        event.preventDefault()
                        selectTalent(visibleOptions[activeIndex])
                      }
                    }}
                  />
                  {menuOpen && visibleOptions.length > 0 && (
                    <ul
                      id={listboxId}
                      className={styles.options}
                      role="listbox"
                      aria-label="Talent Card options"
                    >
                      {visibleOptions.map((position, index) => (
                        <li key={optionKey(position)}>
                          <button
                            id={`${listboxId}-${index}`}
                            type="button"
                            role="option"
                            aria-selected={index === activeIndex}
                            className={index === activeIndex ? styles.activeOption : undefined}
                            onMouseDown={(event) => event.preventDefault()}
                            onMouseEnter={() => setActiveIndex(index)}
                            onClick={() => selectTalent(position)}
                          >
                            <strong>{position.incumbent_name}</strong>
                            <span>
                              {position.position_code} · {position.division} · {position.location || 'Location not provided'}
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </label>
              <button type="button" disabled={!selected} onClick={openSelectedTalentCard}>
                View Talent Card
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

          <section className={styles.poolTablePanel} aria-label="Talent Pool data">
            <div className={styles.poolTableHeader}>
              <div>
                <h2>Talent Pool data</h2>
                <p>Imported Successor Pool information linked to Dashboard nominations.</p>
              </div>
              <span>{filteredPoolTalents.length} of {options.length} Talent Cards</span>
            </div>
            <div className={styles.tableViewport}>
              <table>
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Function</th>
                    <th>Org Unit</th>
                    <th>Salary Grade</th>
                    <th className={styles.filterableHeader}>
                      <span>Readiness Level</span>
                      <details className={styles.headerMultiSelect}>
                        <summary aria-label="Talent Pool Readiness Level filter">
                          {readinessFilters.length
                            ? `${readinessFilters.length} selected`
                            : 'All'}
                        </summary>
                        <div className={styles.headerFilterMenu}>
                          <label>
                            <input
                              type="checkbox"
                              checked={readinessFilters.length === 0}
                              onChange={() => setReadinessFilters([])}
                            />
                            All
                          </label>
                          {READINESS_OPTIONS.map((option) => (
                            <label key={option.value}>
                              <input
                                type="checkbox"
                                checked={readinessFilters.includes(option.value)}
                                onChange={() => toggleReadinessFilter(option.value)}
                              />
                              {option.label}
                            </label>
                          ))}
                        </div>
                      </details>
                    </th>
                    <th className={styles.filterableHeader}>
                      <span>Cross-GB</span>
                      <select
                        className={styles.headerSelect}
                        aria-label="Talent Pool Cross-GB"
                        value={crossGbFilter}
                        onChange={(event) => setCrossGbFilter(event.target.value as typeof crossGbFilter)}
                      >
                        <option value="ALL">All</option>
                        <option value="YES">Yes</option>
                        <option value="NO">No</option>
                      </select>
                    </th>
                    <th className={styles.filterableHeader}>
                      <span>Cross-Function</span>
                      <select
                        className={styles.headerSelect}
                        aria-label="Talent Pool Cross-Function"
                        value={crossFunctionFilter}
                        onChange={(event) => setCrossFunctionFilter(event.target.value as typeof crossFunctionFilter)}
                      >
                        <option value="ALL">All</option>
                        <option value="YES">Yes</option>
                        <option value="NO">No</option>
                      </select>
                    </th>
                    <th>Position Nomination</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredPoolTalents.map((talent) => (
                    <tr key={talent.id}>
                      <td>
                        <Link
                          className={styles.talentNameLink}
                          to={`/talent-review/successors/${talent.incumbent_talent_id}/talent-card?year=2027`}
                        >
                          {talent.incumbent_name}
                        </Link>
                      </td>
                      <td>{talent.function_name || "—"}</td>
                      <td>{talent.org_unit || "—"}</td>
                      <td>{talent.grade || "—"}</td>
                      <td>{READINESS_OPTIONS.find((option) => option.value === talent.readiness_level)?.label || "—"}</td>
                      <td>{talent.cross_gb ? "Yes" : "No"}</td>
                      <td>{talent.cross_function ? "Yes" : "No"}</td>
                      <td>{talent.position_nomination || "N/A"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {reviewQuery.data && reviewQuery.data.total_pages > 1 && (
            <nav className={styles.pagination} aria-label="Incumbent pagination">
              <span>Page {reviewQuery.data.page} of {reviewQuery.data.total_pages}</span>
              <div>
                <button type="button" disabled={page <= 1} onClick={() => changePage(page - 1)}>Previous</button>
                <button
                  type="button"
                  disabled={page >= reviewQuery.data.total_pages}
                  onClick={() => changePage(page + 1)}
                >
                  Next
                </button>
              </div>
            </nav>
          )}
        </>
      )}
    </div>
  )
}
