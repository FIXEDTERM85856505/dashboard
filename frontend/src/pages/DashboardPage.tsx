import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { getSuccessorPoolTalents } from '../api/talents'
import {
  getDashboardSummary,
  getPositions,
  updatePositionFlag,
  type DashboardFilters,
} from '../api/dashboard'
import { NominationEditor } from '../components/nomination/NominationEditor'
import { useAuth } from '../auth/authState'
import { useDebouncedValue } from '../hooks/useDebouncedValue'
import styles from './DashboardPage.module.css'

const PAGE_SIZE = 25

const EMPTY_FILTERS: DashboardFilters = {
  q: '',
  positionLevel: '',
  division: '',
  functionName: '',
  location: '',
  divisionValues: [],
  functionValues: [],
  locationValues: [],
  vacancyRisk: '',
  readiness: '',
  crossGb: '',
  crossFunction: '',
}

const DASHBOARD_STATE_KEY = 'spl-dashboard-view-state'

interface DashboardViewState {
  filters: DashboardFilters
  page: number
  scrollLeft: number
  scrollTop: number
}

function loadDashboardState(): DashboardViewState {
  const fallback = { filters: EMPTY_FILTERS, page: 1, scrollLeft: 0, scrollTop: 0 }
  try {
    const raw = window.sessionStorage.getItem(DASHBOARD_STATE_KEY)
    if (!raw) {
      return fallback
    }
    const stored = JSON.parse(raw) as Partial<DashboardViewState>
    const storedFilters = stored.filters as Partial<DashboardFilters> | undefined
    return {
      filters: {
        q: typeof storedFilters?.q === 'string' ? storedFilters.q : '',
        positionLevel: typeof storedFilters?.positionLevel === 'string' ? storedFilters.positionLevel : '',
        division: typeof storedFilters?.division === 'string' ? storedFilters.division : '',
        functionName: typeof storedFilters?.functionName === 'string' ? storedFilters.functionName : '',
        location: typeof storedFilters?.location === 'string' ? storedFilters.location : '',
        divisionValues: Array.isArray(storedFilters?.divisionValues)
          ? storedFilters.divisionValues.filter((value): value is string => typeof value === 'string')
          : typeof storedFilters?.division === 'string' && storedFilters.division ? [storedFilters.division] : [],
        functionValues: Array.isArray(storedFilters?.functionValues)
          ? storedFilters.functionValues.filter((value): value is string => typeof value === 'string')
          : typeof storedFilters?.functionName === 'string' && storedFilters.functionName ? [storedFilters.functionName] : [],
        locationValues: Array.isArray(storedFilters?.locationValues)
          ? storedFilters.locationValues.filter((value): value is string => typeof value === 'string')
          : typeof storedFilters?.location === 'string' && storedFilters.location ? [storedFilters.location] : [],
        vacancyRisk: storedFilters?.vacancyRisk ?? '',
        readiness: '',
        crossGb: '',
        crossFunction: '',
      },
      page: Number.isInteger(stored.page) && Number(stored.page) > 0 ? Number(stored.page) : 1,
      scrollLeft: typeof stored.scrollLeft === 'number' ? stored.scrollLeft : 0,
      scrollTop: typeof stored.scrollTop === 'number' ? stored.scrollTop : 0,
    }
  } catch {
    return fallback
  }
}

function uniqueFilterOptions(values: Array<string | null | undefined>) {
  return Array.from(
    new Set(values.filter((value): value is string => Boolean(value?.trim()))),
  ).sort((left, right) => left.localeCompare(right))
}

function isLinkedIncumbent(name: string) {
  return /\b(?:Mr|Ms)\b\.?/.test(name)
}

function positionDisplayName(positionName: string | null, positionCode: string) {
  if (positionName?.trim()) {
    return positionName
  }
  return /^POS-\d+$/i.test(positionCode) ? '—' : positionCode
}

function formatCoverageMetric(value: number | undefined, percentage: number | undefined) {
  if (value === undefined || percentage === undefined) {
    return '—'
  }
  return String(value) + ' (' + percentage.toFixed(1) + '%)'
}

interface MultiSelectFilterProps {
  label: string
  options: string[]
  selectedValues: string[]
  onChange: (values: string[]) => void
  showSelectAll?: boolean
  detailsRef: React.RefObject<HTMLDetailsElement | null>
  onSummaryClick: () => void
}

function MultiSelectFilter({
  label,
  options,
  selectedValues,
  onChange,
  showSelectAll,
  detailsRef,
  onSummaryClick,
}: MultiSelectFilterProps) {
  function toggle(value: string) {
    onChange(
      selectedValues.includes(value)
        ? selectedValues.filter((selected) => selected !== value)
        : [...selectedValues, value],
    )
  }

  const allSelected = options.length > 0 && selectedValues.length === options.length

  function handleSelectAll() {
    if (allSelected) {
      onChange([])
    } else {
      onChange([...options])
    }
  }

  // 点击外部收回下拉框 —— 通过直接操作 DOM 关闭 <details>
  useEffect(() => {
    function closeOnOutside(event: Event) {
      if (detailsRef.current && !detailsRef.current.contains(event.target as Node)) {
        detailsRef.current.removeAttribute('open')
      }
    }
    // 监听 document.body：测试环境中 fireEvent.pointerDown 在此元素上触发
    const root = document.body || document
    root.addEventListener('pointerdown', closeOnOutside)
    return () => {
      root.removeEventListener('pointerdown', closeOnOutside)
    }
  }, [detailsRef])

  return (
    <div className={styles.multiSelectFilter}>
      <span>{label}</span>
      <details ref={detailsRef}>
        <summary
          role="button"
          aria-label={label}
          onClick={onSummaryClick}
        >
          {selectedValues.length ? String(selectedValues.length) + ' selected' : 'All'}
        </summary>
        <div
          className={styles.multiSelectOptions}
          role="group"
          aria-label={label + ' options'}
        >
          {showSelectAll && options.length > 0 && (
            <button
              type="button"
              className={styles.selectAllBtn}
              onClick={handleSelectAll}
            >
              {allSelected ? 'Deselect All' : 'Select All'}
            </button>
          )}
          {options.map((option) => (
            <label className={styles.multiSelectOption} key={option}>
              <input
                type="checkbox"
                checked={selectedValues.includes(option)}
                onChange={() => toggle(option)}
              />
              <span>{option}</span>
            </label>
          ))}
        </div>
      </details>
      {selectedValues.length > 0 && (
        <div className={styles.selectedTags} role="list" aria-label={label + ' selected'}>
          {selectedValues.map((value) => (
            <span className={styles.tag} role="listitem" key={value}>
              <span className={styles.tagLabel}>{value}</span>
              <button
                type="button"
                className={styles.tagRemove}
                aria-label={'Remove ' + value}
                onClick={() => toggle(value)}
              >
                &times;
              </button>
            </span>
          ))}
          {selectedValues.length > 1 && (
            <button
              type="button"
              className={styles.clearAll}
              onClick={() => onChange([])}
            >
              Clear all
            </button>
          )}
        </div>
      )}
    </div>
  )
}

export function DashboardPage() {
  const { canEdit } = useAuth()
  const queryClient = useQueryClient()
  const [initialState] = useState(loadDashboardState)
  const [filters, setFilters] = useState<DashboardFilters>(initialState.filters)
  const [page, setPage] = useState(initialState.page)
  const tableViewportRef = useRef<HTMLDivElement>(null)
  const tableScrollRef = useRef({ left: initialState.scrollLeft, top: initialState.scrollTop })
  const restoredTableScrollRef = useRef(false)
  const initialFilterEffectRef = useRef(true)
  const [incumbentMenuOpen, setIncumbentMenuOpen] = useState(false)
  const [incumbentActiveIndex, setIncumbentActiveIndex] = useState(0)
  const divisionDetailsRef = useRef<HTMLDetailsElement>(null)
  const functionDetailsRef = useRef<HTMLDetailsElement>(null)
  const locationDetailsRef = useRef<HTMLDetailsElement>(null)

  const otherDetailsRefs: Record<string, React.RefObject<HTMLDetailsElement | null>[]> = {
    Division: [functionDetailsRef, locationDetailsRef],
    Function: [divisionDetailsRef, locationDetailsRef],
    Location: [divisionDetailsRef, functionDetailsRef],
  }

  function handleSummaryClick(label: string) {
    // 打开当前下拉框时关闭其他两个
    otherDetailsRefs[label].forEach((ref) => {
      if (ref.current) {
        ref.current.open = false
      }
    })
  }
  const debouncedFilters = useDebouncedValue(filters, 350)
  useEffect(() => {
    if (initialFilterEffectRef.current) {
      initialFilterEffectRef.current = false
      return
    }
    setPage(1)
  }, [debouncedFilters])

  useEffect(() => {
    window.sessionStorage.setItem(DASHBOARD_STATE_KEY, JSON.stringify({
      filters,
      page,
      scrollLeft: tableScrollRef.current.left,
      scrollTop: tableScrollRef.current.top,
    }))
  }, [filters, page])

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
  const successorPoolQuery = useQuery({
    queryKey: ['successor-pool-talents'],
    queryFn: ({ signal }) => getSuccessorPoolTalents(signal),
  })
  const flagMutation = useMutation({
    mutationFn: ({
      positionId,
      vacancyRisk,
      version,
    }: {
      positionId: string
      vacancyRisk: boolean
      version: number
    }) => updatePositionFlag(positionId, vacancyRisk, version),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['positions'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] }),
      ])
    },
  })

  const hasError = summaryQuery.isError || positionsQuery.isError
  const isRefreshing = summaryQuery.isFetching || positionsQuery.isFetching
  const summary = summaryQuery.data
  const positions = positionsQuery.data

  useEffect(() => {
    if (!positions || restoredTableScrollRef.current || !tableViewportRef.current) {
      return
    }
    tableViewportRef.current.scrollLeft = tableScrollRef.current.left
    tableViewportRef.current.scrollTop = tableScrollRef.current.top
    restoredTableScrollRef.current = true
  }, [positions])
  const positionLevelOptions = useMemo(
    () => uniqueFilterOptions(positions?.items.map((position) => position.position_level) ?? []),
    [positions],
  )
  // 缓存完整（未筛选）选项列表，确保多选时其他待选项不会消失
  const fullDivisionOptionsRef = useRef<string[]>([])
  const fullFunctionOptionsRef = useRef<string[]>([])
  const fullLocationOptionsRef = useRef<string[]>([])

  const divisionOptions = useMemo(() => {
    const current = uniqueFilterOptions(positions?.items.map((position) => position.division) ?? [])
    if (current.length > fullDivisionOptionsRef.current.length) {
      fullDivisionOptionsRef.current = current
    }
    return fullDivisionOptionsRef.current.length > 0 ? fullDivisionOptionsRef.current : current
  }, [positions])

  const functionOptions = useMemo(() => {
    const current = uniqueFilterOptions(positions?.items.map((position) => position.function_name) ?? [])
    if (current.length > fullFunctionOptionsRef.current.length) {
      fullFunctionOptionsRef.current = current
    }
    return fullFunctionOptionsRef.current.length > 0 ? fullFunctionOptionsRef.current : current
  }, [positions])

  const locationOptions = useMemo(() => {
    const current = uniqueFilterOptions(positions?.items.map((position) => position.location) ?? [])
    if (current.length > fullLocationOptionsRef.current.length) {
      fullLocationOptionsRef.current = current
    }
    return fullLocationOptionsRef.current.length > 0 ? fullLocationOptionsRef.current : current
  }, [positions])
  const incumbentOptions = useMemo(() => {
    const options = new Map<string, { context: string; searchText: string }>()
    const successorPoolTalents = Array.isArray(successorPoolQuery.data)
      ? successorPoolQuery.data
      : []
    successorPoolTalents.forEach((talent) => {
      const context = talent.position_nomination || "N/A"
      options.set(talent.display_name, {
        context,
        searchText: [
          talent.display_name,
          talent.successor_no,
          context,
          talent.function_name,
        ].filter(Boolean).join(" "),
      })
    })
    return Array.from(options, ([name, option]) => ({ name, ...option })).sort((a, b) =>
      a.name.localeCompare(b.name),
    )
  }, [successorPoolQuery.data])
  const visibleIncumbentOptions = useMemo(() => {
    const query = filters.q.trim().toLocaleLowerCase()
    if (!query) {
      return incumbentOptions
    }
    return incumbentOptions.filter((option) =>
      option.searchText.toLocaleLowerCase().includes(query),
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

  function rememberTableScroll(event: React.UIEvent<HTMLDivElement>) {
    tableScrollRef.current = {
      left: event.currentTarget.scrollLeft,
      top: event.currentTarget.scrollTop,
    }
    window.sessionStorage.setItem(DASHBOARD_STATE_KEY, JSON.stringify({
      filters,
      page,
      scrollLeft: tableScrollRef.current.left,
      scrollTop: tableScrollRef.current.top,
    }))
  }

  function retry() {
    void summaryQuery.refetch()
    void positionsQuery.refetch()
  }

  const refreshNominations = useCallback(async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['positions'] }),
      queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] }),
      queryClient.invalidateQueries({ queryKey: ['managed-talents'] }),
      queryClient.invalidateQueries({ queryKey: ['talent-review-cards'] }),
      queryClient.invalidateQueries({ queryKey: ['calibration-detail'] }),
      queryClient.invalidateQueries({ queryKey: ['talent-card-detail'] }),
    ])
  }, [queryClient])


  return (
    <div className={styles.workspace} aria-busy={isRefreshing}>
      <section className={styles.metricsSection} aria-label="Coverage metrics">
        <dl className={styles.metrics}>
          <div>
            <dt>Total successor</dt>
            <dd>{summary?.total_successors ?? '—'}</dd>
          </div>
          <div>
            <dt>Total positions</dt>
            <dd>{summary?.total_positions ?? '—'}</dd>
          </div>
          <div>
            <dt>Position with 2 successors</dt>
            <dd>{formatCoverageMetric(
              summary?.positions_with_two_successors,
              summary?.positions_with_two_successors_percentage,
            )}</dd>
          </div>
          <div>
            <dt>Position with 1 Ready-Now successor</dt>
            <dd>{formatCoverageMetric(
              summary?.positions_with_ready_now_successor,
              summary?.positions_with_ready_now_successor_percentage,
            )}</dd>
          </div>
          <div>
            <dt>Position with 1 Cross-GB successor</dt>
            <dd>{formatCoverageMetric(
              summary?.positions_with_cross_gb_successor,
              summary?.positions_with_cross_gb_successor_percentage,
            )}</dd>
          </div>
        </dl>
      </section>

      <section className={styles.positionsSection} aria-label="Position list">
        <fieldset className={styles.filters}>
          <legend>Position filters</legend>
          <label className={styles.searchField}>
            <span>Free Search</span>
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
                aria-label="Free Search"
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
                placeholder="Enter a name, position"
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
                  aria-label="Incumbent suggestions"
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
            <span>Position level</span>
            <select
              value={filters.positionLevel}
              onChange={(event) => updateFilter('positionLevel', event.target.value)}
            >
              <option value="">All</option>
              {positionLevelOptions.map((option) => (
                <option key={option} value={option}>{option}</option>
              ))}
            </select>
          </label>
          <MultiSelectFilter
            label="Division"
            options={divisionOptions}
            selectedValues={filters.divisionValues ?? []}
            onChange={(values) => updateFilter('divisionValues', values)}
            showSelectAll
            detailsRef={divisionDetailsRef}
            onSummaryClick={() => handleSummaryClick('Division')}
          />
          <MultiSelectFilter
            label="Function"
            options={functionOptions}
            selectedValues={filters.functionValues ?? []}
            onChange={(values) => updateFilter('functionValues', values)}
            detailsRef={functionDetailsRef}
            onSummaryClick={() => handleSummaryClick('Function')}
          />
          <MultiSelectFilter
            label="Location"
            options={locationOptions}
            selectedValues={filters.locationValues ?? []}
            onChange={(values) => updateFilter('locationValues', values)}
            detailsRef={locationDetailsRef}
            onSummaryClick={() => handleSummaryClick('Location')}
          />
          <div className={styles.filterField}>
            <div className={styles.filterLabel}>
              <label htmlFor="flag-position-filter">Flag Position</label>
              <span className={styles.flagDefinition}>
                <button
                  type="button"
                  aria-label="Show Flag Position definition"
                  aria-describedby="flag-position-definition"
                >
                  i
                </button>
                <span
                  id="flag-position-definition"
                  className={styles.flagDefinitionTooltip}
                  role="tooltip"
                >
                  Potential Position Vacancy within 2 years
                </span>
              </span>
            </div>
            <select
              id="flag-position-filter"
              aria-describedby="flag-position-definition"
              value={filters.vacancyRisk}
              onChange={(event) =>
                updateFilter(
                  'vacancyRisk',
                  event.target.value as DashboardFilters['vacancyRisk'],
                )
              }
            >
              <option value="">All</option>
              <option value="true">Yes</option>
              <option value="false">No</option>
            </select>
          </div>
        </fieldset>

        {hasError && (
          <div className={styles.errorBanner} role="alert">
            <div>
              <strong>Position data is temporarily unavailable</strong>
              <p>The most recent valid result is retained. Check the service and try again.</p>
            </div>
            <button type="button" onClick={retry}>
              Retry
            </button>
          </div>
        )}

        {!positions && !hasError && (
          <div className={styles.loadingState} role="status">
            Loading position data…
          </div>
        )}

        {positions && positions.items.length === 0 && (
          <div className={styles.emptyState}>
            <strong>No matching positions</strong>
            <p>Adjust the keyword or organization filters and try again.</p>
          </div>
        )}

        {positions && positions.items.length > 0 && (
          <div ref={tableViewportRef} className={styles.tableViewport} tabIndex={0} aria-label="Position overview table" onScroll={rememberTableScroll}>
            <table>
              <caption>Positions and nominations across three readiness horizons</caption>
              <colgroup>
                <col className={styles.divisionColumn} />
                <col className={styles.functionColumn} />
                <col className={styles.positionColumn} />
                <col className={styles.positionLevelColumn} />
                <col className={styles.locationColumn} />
                <col className={styles.incumbentColumn} />
                <col className={styles.flagPositionColumn} />
                <col className={styles.readinessColumn} />
                <col className={styles.readinessColumn} />
                <col className={styles.readinessColumn} />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">Division</th>
                  <th scope="col">Function</th>
                  <th scope="col">Position</th>
                  <th scope="col">Position level</th>
                  <th scope="col">Location</th>
                  <th scope="col">Incumbent</th>
                  <th scope="col" aria-labelledby="flag-position-column-label">
                    <span className={styles.tableHeaderLabel}>
                      <span id="flag-position-column-label">Flag Position</span>
                      <span className={styles.flagDefinition}>
                        <button
                          type="button"
                          aria-label="Show table Flag Position definition"
                          aria-describedby="flag-position-table-definition"
                        >
                          i
                        </button>
                        <span
                          id="flag-position-table-definition"
                          className={styles.flagDefinitionTooltip}
                          role="tooltip"
                        >
                          Potential Position Vacancy within 2 years
                        </span>
                      </span>
                    </span>
                  </th>
                  <th scope="col">Ready-Now</th>
                  <th scope="col">2–3 years</th>
                  <th scope="col">3 years+</th>
                </tr>
              </thead>
              <tbody>
                {positions.items.map((position) => (
                  <tr key={position.id}>
                    <td>{position.division}</td>
                    <td>{position.function_name || '—'}</td>
                    <td className={styles.positionCell}>
                      <strong>{positionDisplayName(position.position_name, position.position_code)}</strong>
                    </td>
                    <td>{position.position_level || '—'}</td>
                    <td>{position.location || '—'}</td>
                    <td>
                      {position.incumbent_name && position.incumbent_talent_id && isLinkedIncumbent(position.incumbent_name) ? (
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
                      <button
                        type="button"
                        className={
                          position.vacancy_risk ? styles.riskBadge : styles.normalBadge
                        }
                        aria-label={`Set Flag Position to ${
                          position.vacancy_risk ? 'No' : 'Yes'
                        } for ${position.position_name || position.position_code}`}
                        aria-pressed={position.vacancy_risk}
                        disabled={
                          !canEdit
                          || (
                            flagMutation.isPending
                            && flagMutation.variables?.positionId === position.id
                          )
                        }
                        onClick={() => flagMutation.mutate({
                          positionId: position.id,
                          vacancyRisk: !position.vacancy_risk,
                          version: position.version,
                        })}
                      >
                        {flagMutation.isPending
                          && flagMutation.variables?.positionId === position.id
                          ? 'Saving…'
                          : position.vacancy_risk ? 'Yes' : 'No'}
                      </button>
                    </td>
                    <td>
                      <NominationEditor
                        positionId={position.id}
                        readiness="READY_NOW"
                        label="Ready-Now"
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
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {positions && positions.total_pages > 0 && (
          <nav className={styles.pagination} aria-label="Position pagination">
            <span>
              Page {positions.page} of {positions.total_pages}
            </span>
            <div>
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((current) => Math.max(1, current - 1))}
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= positions.total_pages}
                onClick={() => setPage((current) => current + 1)}
              >
                Next
              </button>
            </div>
          </nav>
        )}
      </section>
    </div>
  )
}
