import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/authState'
import {
  exportSuccessorPoolTalentCardPdfs,
  importPositionWorkbook,
} from '../api/dataTransfer'
import { getSuccessorPoolTalents } from '../api/talents'
import styles from './TalentReviewPage.module.css'

const TALENT_CARD_SELECTION_KEY = 'spl-dashboard.talent-card-selection'
const TALENT_CARD_PAGE_KEY = 'spl-dashboard.talent-card-page'
type TalentCardSummary = {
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
  const reviewQuery = useQuery({
    queryKey: ['successor-pool-talents'],
    queryFn: async ({ signal }) => {
      const talents = await getSuccessorPoolTalents(signal)
      return {
        items: talents.map((talent) => ({
          id: talent.id,
          position_code: talent.successor_no,
          position_name: null,
          division: '',
          function_name: null,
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
        queryClient.invalidateQueries({ queryKey: ['positions'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] }),
        queryClient.invalidateQueries({ queryKey: ['talent-card-detail'] }),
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
