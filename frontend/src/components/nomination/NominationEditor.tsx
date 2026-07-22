import { useMutation, useQuery } from '@tanstack/react-query'
import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import type { NominationSummary, ReadinessLevel } from '../../api/dashboard'
import {
  createNomination,
  deleteNomination,
  searchTalents,
  updateNomination,
  type TalentSearchItem,
} from '../../api/nominations'
import { useDebouncedValue } from '../../hooks/useDebouncedValue'
import { AutosaveField } from './AutosaveField'
import styles from './NominationEditor.module.css'

const READINESS_OPTIONS: Array<{ value: ReadinessLevel; label: string }> = [
  { value: 'READY_NOW', label: 'Ready-now' },
  { value: 'READY_2_3_YEARS', label: '2–3 years' },
  { value: 'READY_3_PLUS_YEARS', label: '3 years+' },
]

interface SharedProps {
  positionId: string
  readiness: ReadinessLevel
  onChanged: () => Promise<void>
}

interface TalentComboboxProps extends SharedProps {
  inputId: string
  activationKey: number
}

function TalentCombobox({
  positionId,
  readiness,
  onChanged,
  inputId,
  activationKey,
}: TalentComboboxProps) {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [activeIndex, setActiveIndex] = useState(-1)
  const [selectedTalent, setSelectedTalent] = useState<TalentSearchItem | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const debouncedQuery = useDebouncedValue(query, 250)
  const listboxId = `${inputId}-results`
  const normalizedQuery = debouncedQuery.trim()
  const canSearch = normalizedQuery.length === 0 || normalizedQuery.length >= 2

  const searchQuery = useQuery({
    queryKey: ['talent-search', positionId, normalizedQuery],
    queryFn: ({ signal }) => searchTalents(normalizedQuery, positionId, signal),
    enabled: open && canSearch,
    retry: false,
  })
  const results = useMemo(() => searchQuery.data ?? [], [searchQuery.data])

  useEffect(() => {
    setActiveIndex(results.length > 0 ? 0 : -1)
  }, [results])

  useEffect(() => {
    if (activationKey > 0) {
      setOpen(true)
      inputRef.current?.focus()
    }
  }, [activationKey])

  const createMutation = useMutation({
    mutationFn: (talent: TalentSearchItem) =>
      createNomination(positionId, {
        readiness,
        source_type: 'DROPDOWN',
        talent_id: talent.id,
      }),
    onSuccess: async () => {
      setQuery('')
      setOpen(false)
      setSelectedTalent(null)
      await onChanged()
      inputRef.current?.focus()
    },
  })

  function selectTalent(talent: TalentSearchItem) {
    if (createMutation.isPending) {
      return
    }
    setSelectedTalent(talent)
    setQuery(talent.display_name)
    setOpen(false)
    createMutation.reset()
  }

  function saveSelectedTalent() {
    if (
      selectedTalent
      && !createMutation.isPending
      && window.confirm(
        `Save “${selectedTalent.display_name}” as ${READINESS_OPTIONS.find((option) => option.value === readiness)?.label || readiness} talent?`,
      )
    ) {
      createMutation.mutate(selectedTalent)
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Escape') {
      setOpen(false)
      return
    }
    if (results.length === 0) {
      return
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setOpen(true)
      setActiveIndex((current) => Math.min(results.length - 1, current + 1))
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      setOpen(true)
      setActiveIndex((current) => Math.max(0, current - 1))
    } else if (event.key === 'Enter' && open && activeIndex >= 0) {
      event.preventDefault()
      selectTalent(results[activeIndex])
    }
  }

  const showResults = open && (query.trim().length === 0 || query.trim().length >= 2)

  return (
    <div
      className={styles.combobox}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
          setOpen(false)
        }
      }}
    >
      <input
        id={inputId}
        ref={inputRef}
        role="combobox"
        aria-label="Search and nominate talent"
        aria-autocomplete="list"
        aria-expanded={showResults}
        aria-controls={listboxId}
        aria-activedescendant={
          showResults && activeIndex >= 0 ? `${listboxId}-${activeIndex}` : undefined
        }
        value={query}
        maxLength={160}
        placeholder="Search by name or open the list"
        autoComplete="off"
        onChange={(event) => {
          setQuery(event.target.value)
          setSelectedTalent(null)
          createMutation.reset()
          setOpen(true)
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={handleKeyDown}
      />

      {showResults && (
        <div className={styles.resultPanel}>
          {searchQuery.isFetching && <span className={styles.resultState}>Searching…</span>}
          {searchQuery.isError && (
            <div className={styles.resultState} role="alert">
              <span>Talent search failed</span>
              <button type="button" onClick={() => void searchQuery.refetch()}>
                Retry
              </button>
            </div>
          )}
          {!searchQuery.isFetching && !searchQuery.isError && results.length === 0 && (
            <span className={styles.resultState}>No matching talent found</span>
          )}
          {results.length > 0 && (
            <ul id={listboxId} role="listbox" aria-label="Talent search results">
              {results.map((talent, index) => (
                <li key={talent.id}>
                  <button
                    id={`${listboxId}-${index}`}
                    type="button"
                    role="option"
                    aria-selected={index === activeIndex}
                    className={index === activeIndex ? styles.activeOption : undefined}
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => selectTalent(talent)}
                  >
                    <strong>{talent.display_name}</strong>
                    <span>
                      {[talent.division, talent.function_name, talent.location]
                        .filter(Boolean)
                        .join(' · ') || 'Organization information not provided'}
                    </span>
                    <small>{talent.associated_position_count} associated positions</small>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {selectedTalent && (
        <div className={styles.selectionFooter}>
          <span aria-live="polite">
            Selected: <strong>{selectedTalent.display_name}</strong>
          </span>
          <div className={styles.selectionActions}>
            <button
              type="button"
              onClick={() => {
                setSelectedTalent(null)
                setQuery('')
                setOpen(true)
                inputRef.current?.focus()
              }}
            >
              Clear
            </button>
            <button
              type="button"
              className={styles.saveSelection}
              disabled={createMutation.isPending}
              onClick={saveSelectedTalent}
            >
              {createMutation.isPending ? 'Saving…' : 'Save'}
            </button>
          </div>
        </div>
      )}

      {createMutation.isError && (
        <span className={styles.inlineError} role="alert">
          Nomination could not be saved. Check for duplicates and try again.
        </span>
      )}
    </div>
  )
}

function ManualDraft({ positionId, readiness, onChanged }: SharedProps) {
  const [value, setValue] = useState('')
  const [status, setStatus] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')
  const valueRef = useRef('')
  const nominationIdRef = useRef<string | null>(null)
  const nominationVersionRef = useRef<number | null>(null)
  const inFlightRef = useRef(false)
  const queuedRef = useRef(false)
  const sequenceRef = useRef(0)
  const flushRef = useRef<() => Promise<void>>(async () => undefined)

  const flush = useCallback(async () => {
    const normalizedValue = valueRef.current.trim()
    if (!normalizedValue) {
      if (valueRef.current) {
        setStatus('error')
      }
      return
    }
    if (inFlightRef.current) {
      queuedRef.current = true
      return
    }

    inFlightRef.current = true
    queuedRef.current = false
    const sequence = ++sequenceRef.current
    setStatus('saving')
    try {
      if (nominationIdRef.current === null) {
        const created = await createNomination(positionId, {
          readiness,
          source_type: 'MANUAL',
          manual_input: normalizedValue,
        })
        nominationIdRef.current = created.id
        nominationVersionRef.current = created.version
      } else {
        const updated = await updateNomination(nominationIdRef.current, {
          manual_input: normalizedValue,
          version: nominationVersionRef.current ?? 1,
        })
        nominationVersionRef.current = updated.version
      }

      if (sequence === sequenceRef.current && valueRef.current.trim() === normalizedValue) {
        await onChanged()
        valueRef.current = ''
        nominationIdRef.current = null
        nominationVersionRef.current = null
        setValue('')
        setStatus('saved')
      }
    } catch {
      if (sequence === sequenceRef.current) {
        setStatus('error')
      }
    } finally {
      inFlightRef.current = false
      if (queuedRef.current || valueRef.current.trim() !== normalizedValue) {
        queuedRef.current = false
        void flushRef.current()
      }
    }
  }, [onChanged, positionId, readiness])
  flushRef.current = flush

  useEffect(() => {
    if (!value.trim()) {
      return
    }
    const timer = window.setTimeout(() => void flushRef.current(), 800)
    return () => window.clearTimeout(timer)
  }, [value])

  return (
    <div className={styles.manualDraft}>
      <textarea
        rows={3}
        value={value}
        maxLength={500}
        aria-label="Manual nomination name or note"
        placeholder="Enter a manual name or note; changes save automatically"
        onChange={(event) => {
          valueRef.current = event.target.value
          setValue(event.target.value)
          if (status === 'error' || status === 'saved') {
            setStatus('idle')
          }
        }}
        onBlur={() => void flushRef.current()}
      />
      <div className={styles.draftFooter} aria-live="polite">
        <span className={status === 'error' ? styles.saveError : styles.saveStatus}>
          {status === 'saving'
            ? 'Saving'
            : status === 'saved'
              ? 'Saved'
              : status === 'error'
                ? 'Save failed'
                : `${value.length}/500`}
        </span>
        {status === 'error' && (
          <button type="button" className={styles.retryButton} onClick={() => void flushRef.current()}>
            Retry
          </button>
        )}
      </div>
    </div>
  )
}

interface NominationTagProps {
  nomination: NominationSummary
  positionId: string
  onChanged: () => Promise<void>
  focusTargetId: string
  readOnly: boolean
}

function NominationTag({
  nomination,
  positionId,
  onChanged,
  focusTargetId,
  readOnly,
}: NominationTagProps) {
  const [confirmDelete, setConfirmDelete] = useState(false)
  const name = nomination.display_name || nomination.manual_input || 'Unnamed nomination'
  const moveMutation = useMutation({
    mutationFn: (readiness: ReadinessLevel) =>
      updateNomination(nomination.id, { readiness, version: nomination.version }),
    onSuccess: onChanged,
  })
  const deleteMutation = useMutation({
    mutationFn: () => deleteNomination(nomination.id, nomination.version),
    onSuccess: async () => {
      await onChanged()
      document.getElementById(focusTargetId)?.focus()
    },
  })

  return (
    <li className={styles.nominationTag}>
      <div className={styles.tagHeading}>
        {nomination.source_type === 'DROPDOWN' && nomination.talent_id ? (
          <a
            href={`/positions/${positionId}/talents/${nomination.talent_id}/calibration?year=2027`}
          >
            {name}
          </a>
        ) : (
          <span className={styles.manualType}>{readOnly ? name : 'Manual'}</span>
        )}
        {nomination.cross_gb && <span className={styles.crossType}>Cross-GB</span>}
      </div>

      {!readOnly && nomination.source_type === 'MANUAL' && (
        <AutosaveField
          nominationId={nomination.id}
          initialVersion={nomination.version}
          field="manual_input"
          initialValue={nomination.manual_input || ''}
          label={`Edit manual content for ${name}`}
          maxLength={500}
          onChanged={onChanged}
        />
      )}

      {readOnly ? (
        nomination.nomination_note && <span>{nomination.nomination_note}</span>
      ) : (
        <AutosaveField
          nominationId={nomination.id}
          initialVersion={nomination.version}
          field="nomination_note"
          initialValue={nomination.nomination_note || ''}
          label={`Nomination note for ${name}`}
          maxLength={2000}
          multiline
          onChanged={onChanged}
        />
      )}

      {!readOnly && <div className={styles.tagActions}>
        <label>
          <span className={styles.visuallyHidden}>Change readiness for {name}</span>
          <select
            aria-label={`Change readiness for ${name}`}
            value={nomination.readiness}
            disabled={moveMutation.isPending}
            onChange={(event) => moveMutation.mutate(event.target.value as ReadinessLevel)}
          >
            {READINESS_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        {!confirmDelete ? (
          <button type="button" onClick={() => setConfirmDelete(true)}>
            Delete
          </button>
        ) : (
          <span className={styles.deleteConfirm} role="group" aria-label={`Confirm deletion of ${name}`}>
            <button type="button" onClick={() => deleteMutation.mutate()}>
              Confirm
            </button>
            <button type="button" onClick={() => setConfirmDelete(false)}>
              Cancel
            </button>
          </span>
        )}
      </div>}
      {(moveMutation.isError || deleteMutation.isError) && (
        <span className={styles.inlineError} role="alert">
          The operation failed. Your content is retained; try again.
        </span>
      )}
    </li>
  )
}

interface NominationEditorProps extends SharedProps {
  nominations: NominationSummary[]
  label: string
  readOnly?: boolean
}

export function NominationEditor({
  positionId,
  readiness,
  nominations,
  label,
  onChanged,
  readOnly = false,
}: NominationEditorProps) {
  const [mode, setMode] = useState<'search' | 'manual'>('search')
  const [searchActivation, setSearchActivation] = useState(0)
  const stableId = useId().replaceAll(':', '')
  const modeButtonId = `nomination-mode-${stableId}`
  const inputId = `talent-search-${stableId}`

  return (
    <div className={styles.editor} aria-label={`${label} nomination editor`}>
      {nominations.length > 0 && (
        <ul className={styles.tagList}>
          {nominations.map((nomination) => (
            <NominationTag
              key={nomination.id}
              nomination={nomination}
              positionId={positionId}
              onChanged={onChanged}
              focusTargetId={modeButtonId}
              readOnly={readOnly}
            />
          ))}
        </ul>
      )}

      {!readOnly && <div className={styles.modeSwitch} role="group" aria-label={`${label} add mode`}>
        <button
          id={modeButtonId}
          type="button"
          aria-pressed={mode === 'search'}
          onClick={() => {
            setMode('search')
            setSearchActivation((current) => current + 1)
          }}
        >
          Select talent
        </button>
        <button
          type="button"
          aria-pressed={mode === 'manual'}
          onClick={() => setMode('manual')}
        >
          Manual entry
        </button>
      </div>}

      {!readOnly && (mode === 'search' ? (
        <TalentCombobox
          positionId={positionId}
          readiness={readiness}
          onChanged={onChanged}
          inputId={inputId}
          activationKey={searchActivation}
        />
      ) : (
        <ManualDraft positionId={positionId} readiness={readiness} onChanged={onChanged} />
      ))}
    </div>
  )
}
