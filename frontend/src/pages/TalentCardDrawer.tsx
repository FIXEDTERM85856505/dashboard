import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useAuth } from '../auth/authState'
import { ApiError } from '../api/client'
import {
  getSuccessorPoolTalentCard,
  getTalentCard,
  saveSuccessorPoolTalentCard,
  saveTalentCard,
  type CalibrationDetail,
  type CalibrationReadinessTrackingData,
  type TalentCardUpdate,
} from '../api/calibration'
import { getPositions, type PositionListItem, type ReadinessLevel } from '../api/dashboard'
import { createNomination, deleteNomination, updateNomination } from '../api/nominations'
import styles from './TalentCardDrawer.module.css'

function toDraft(detail: CalibrationDetail): TalentCardUpdate {
  const trackingRows = detail.meeting_result.readiness_tracking ?? []
  const rowsByNomination = new Map(
    trackingRows
      .filter((row) => row.nomination_id)
      .map((row) => [row.nomination_id, row]),
  )
  const legacyRows = new Map(
    trackingRows
      .filter((row) => !row.nomination_id)
      .map((row) => [row.readiness, row]),
  )
  const migratedReadiness = new Set<ReadinessLevel>()
  const trackingDraftRows: CalibrationReadinessTrackingData[] = detail.talent_nominations.map((assignment) => {
    const exactRow = rowsByNomination.get(assignment.id)
    const legacyRow = migratedReadiness.has(assignment.readiness)
      ? undefined
      : legacyRows.get(assignment.readiness)
    migratedReadiness.add(assignment.readiness)
    return {
      readiness: assignment.readiness,
      nomination_id: assignment.id,
      next_step_development: exactRow?.next_step_development ?? legacyRow?.next_step_development ?? null,
      cross_gb: exactRow?.cross_gb ?? legacyRow?.cross_gb ?? null,
      cross_function: exactRow?.cross_function ?? legacyRow?.cross_function ?? null,
      position_mapping_id: null,
      position_mapping: exactRow?.position_mapping ?? legacyRow?.position_mapping ?? null,
      movement_year: exactRow?.movement_year ?? legacyRow?.movement_year ?? null,
      follow_up_action: exactRow?.follow_up_action ?? legacyRow?.follow_up_action ?? null,
      responsible: exactRow?.responsible ?? legacyRow?.responsible ?? null,
      tracking_time: exactRow?.tracking_time ?? legacyRow?.tracking_time ?? null,
    }
  })
  const assignedReadiness = new Set(
    detail.talent_nominations.map((assignment) => assignment.readiness),
  )
  for (const readiness of [
    'READY_NOW',
    'READY_2_3_YEARS',
    'READY_3_PLUS_YEARS',
  ] as ReadinessLevel[]) {
    if (assignedReadiness.has(readiness)) {
      continue
    }
    const row = legacyRows.get(readiness)
    trackingDraftRows.push({
      readiness,
      nomination_id: null,
      next_step_development: row?.next_step_development ?? null,
      cross_gb: row?.cross_gb ?? null,
      cross_function: row?.cross_function ?? null,
      position_mapping_id: null,
      position_mapping: row?.position_mapping ?? null,
      movement_year: row?.movement_year ?? null,
      follow_up_action: row?.follow_up_action ?? null,
      responsible: row?.responsible ?? null,
      tracking_time: row?.tracking_time ?? null,
    })
  }

  return {
    talent: {
      version: detail.talent.version,
      display_name: detail.talent.display_name,
      org_unit: detail.talent.org_unit ?? null,
      grade: detail.talent.grade,
      division: detail.talent.division,
      function_name: detail.talent.function_name,
      location: detail.talent.location,
      current_position_since: detail.talent.current_position_since,
      tenure_count: detail.talent.tenure_count,
      key_to_retain: detail.talent.key_to_retain,
    },
    position: {
      version: detail.position.version,
      position_name: detail.position.position_name,
      position_level: detail.position.position_level,
      division: detail.position.division,
      function_name: detail.position.function_name,
      location: detail.position.location,
      span_of_control: detail.position.span_of_control,
    },
    assessment: {
      version: detail.assessment.version,
      competency_leadership: detail.assessment.competency_leadership,
      potential_willingness: detail.assessment.potential_willingness,
      mobility_check: detail.assessment.mobility_check,
      cross_division: detail.assessment.cross_division,
      cross_function: detail.assessment.cross_function,
      international_experience: detail.assessment.international_experience,
      leadership_experience: detail.assessment.leadership_experience,
      project_experience: detail.assessment.project_experience,
      movement_notes: detail.assessment.movement_notes,
    },
    meeting_result: {
      version: detail.meeting_result.version,
      ready_now_result: detail.meeting_result.ready_now_result,
      ready_2_3_result: detail.meeting_result.ready_2_3_result,
      ready_3_5_result: detail.meeting_result.ready_3_5_result,
      development_action: detail.meeting_result.development_action,
      readiness_tracking: trackingDraftRows,
    },
  }
}

function nullableText(value: string): string | null {
  const trimmed = value.trim()
  return trimmed || null
}

function readinessLabel(readiness: string | undefined): string {
  switch (readiness) {
    case 'READY_NOW':
      return 'Ready-Now'
    case 'READY_2_3_YEARS':
      return '2–3 yrs ready'
    case 'READY_3_PLUS_YEARS':
      return '3 yrs+ ready'
    default:
      return '—'
  }
}

const READINESS_POSITION_ROWS: Array<{
  readiness: ReadinessLevel
  trackingLabel: string
}> = [
  { readiness: 'READY_NOW', trackingLabel: 'Ready-Now' },
  { readiness: 'READY_2_3_YEARS', trackingLabel: '2–3 yrs ready' },
  { readiness: 'READY_3_PLUS_YEARS', trackingLabel: '3yrs+ ready' },
]

function positionLabel(position: Pick<PositionListItem, 'position_code' | 'position_name'>) {
  return position.position_name || position.position_code
}

interface PositionSearchProps {
  label: string
  value?: { id: string; label: string }
  disabled: boolean
  excludedIds?: Set<string>
  onSelect: (positionId: string) => void
}

function PositionSearch({
  label,
  value,
  disabled,
  excludedIds = new Set(),
  onSelect,
}: PositionSearchProps) {
  const listId = useId()
  const [query, setQuery] = useState(value?.label ?? '')
  const searchQuery = useQuery({
    queryKey: ['talent-card-position-search', query],
    queryFn: ({ signal }) => getPositions({
      q: query.trim(),
      positionLevel: '',
      division: '',
      functionName: '',
      location: '',
      vacancyRisk: '',
      readiness: '',
    }, 1, 20, signal),
    enabled: !disabled,
    retry: false,
  })
  const options = (searchQuery.data?.items ?? []).filter(
    (position) => position.id === value?.id || !excludedIds.has(position.id),
  )

  useEffect(() => {
    setQuery(value?.label ?? '')
  }, [value?.id, value?.label])

  function selectExact(nextQuery: string) {
    const normalized = nextQuery.trim().toLocaleLowerCase()
    const match = options.find(
      (position) => positionLabel(position).toLocaleLowerCase() === normalized,
    )
    if (!match || match.id === value?.id) {
      return
    }
    onSelect(match.id)
    if (!value) {
      setQuery('')
    }
  }

  return (
    <>
      <input
        aria-label={label}
        autoComplete="off"
        disabled={disabled}
        list={listId}
        placeholder={value ? 'Search position' : 'Add a position'}
        value={query}
        onBlur={() => {
          selectExact(query)
          if (value && !options.some((position) =>
            positionLabel(position).toLocaleLowerCase() === query.trim().toLocaleLowerCase()
          )) {
            setQuery(value.label)
          }
        }}
        onChange={(event) => {
          setQuery(event.target.value)
          selectExact(event.target.value)
        }}
      />
      <datalist id={listId}>
        {options.map((position) => (
          <option key={position.id} value={positionLabel(position)} />
        ))}
      </datalist>
    </>
  )
}

function checkStatusLabel(status: string | undefined): 'Meet' | 'Not Meet' | 'N/A' {
  if (status === 'NOT_AVAILABLE') {
    return 'N/A'
  }
  return status === 'MEET' ? 'Meet' : 'Not Meet'
}

function talentCheckRows(detail: CalibrationDetail) {
  const checkByCode = new Map(detail.checks.map((check) => [check.code, check]))
  return [
    {
      code: 'PERFORMANCE',
      label: 'Performance check',
      message: 'latest performance >= ++',
      value: checkStatusLabel(checkByCode.get('PERFORMANCE')?.status),
    },
    {
      code: 'TENURE',
      label: 'Tenure check',
      message: 'current position >2 yrs',
      value: checkStatusLabel(checkByCode.get('TENURE')?.status),
    },
    {
      code: 'RETIREMENT',
      label: 'Retirement check',
      message: 'Retirement yrs >5',
      value: checkStatusLabel(checkByCode.get('RETIREMENT')?.status),
    },
    {
      code: 'TP_INFO',
      label: 'TP Info',
      value: detail.talent.tp_info || '—',
    },
    {
      code: 'CAREER_ELEMENT',
      label: 'TP2 Career Element',
      value: checkStatusLabel(checkByCode.get('CAREER_ELEMENT')?.status),
    },
    {
      code: 'READINESS_POOL',
      label: 'Recommend for...',
      value: readinessLabel(
        detail.talent.readiness_recommendation ?? detail.nominations[0]?.readiness,
      ),
    },
  ]
}

function workHistorySummary(draft: TalentCardUpdate): string {
  const tenure = draft.talent.tenure_count?.trim()
  const functionName = draft.position.function_name || draft.talent.function_name
  const division = draft.position.division || draft.talent.division
  const since = draft.talent.current_position_since
  const experience = [
    tenure,
    functionName ? functionName + " experience" : "",
    division ? "in " + division : "",
  ]
    .filter(Boolean)
    .join(" ")

  if (!experience) {
    return "No work history recorded."
  }
  return experience + (since ? " since " + since : "") + "."
}

interface TalentCardDrawerProps {
  presentation?: 'drawer' | 'page'
  closeTo?: string
  source?: 'position' | 'successor-pool'
}

export function TalentCardDrawer({
  presentation = 'drawer',
  closeTo = '/',
  source = 'position',
}: TalentCardDrawerProps) {
  const isPage = presentation === 'page'
  const [isExpanded, setIsExpanded] = useState(false)
  const { canEdit } = useAuth()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const { positionId = '', talentId = '' } = useParams()
  const [searchParams] = useSearchParams()
  const closeButtonRef = useRef<HTMLButtonElement>(null)
  const priorFocusRef = useRef<HTMLElement | null>(null)
  const year = Number(searchParams.get('year') || '')
  const validYear = Number.isInteger(year) && year >= 2000 && year <= 2100
  const isSuccessorPoolCard = source === 'successor-pool'
  const detailQueryKey = ['talent-card-detail', source, positionId, talentId, year]
  const detailQuery = useQuery({
    queryKey: detailQueryKey,
    queryFn: ({ signal }) => isSuccessorPoolCard
      ? getSuccessorPoolTalentCard(talentId, year, signal)
      : getTalentCard(positionId, talentId, year, signal),
    enabled: Boolean(talentId && validYear && (isSuccessorPoolCard || positionId)),
    retry: false,
  })
  const baseDraft = useMemo(
    () => (detailQuery.data ? toDraft(detailQuery.data) : null),
    [detailQuery.data],
  )
  const [draft, setDraft] = useState<TalentCardUpdate | null>(null)

  useEffect(() => {
    if (baseDraft) {
      setDraft(baseDraft)
    }
  }, [baseDraft])

  useEffect(() => {
    priorFocusRef.current = document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null
    closeButtonRef.current?.focus()
    return () => priorFocusRef.current?.focus()
  }, [])

  const isDirty = Boolean(
    draft && baseDraft && JSON.stringify(draft) !== JSON.stringify(baseDraft),
  )
  const isSubmitted = detailQuery.data?.meeting_result.meeting_status === 'SUBMITTED'
  const canWrite = canEdit && !isSubmitted
  const updateMutation = useMutation({
    mutationFn: (value: TalentCardUpdate) =>
      isSuccessorPoolCard
        ? saveSuccessorPoolTalentCard(talentId, year, value)
        : saveTalentCard(positionId, talentId, year, value),
    onSuccess: async (saved) => {
      queryClient.setQueryData(detailQueryKey, saved)
      setDraft(toDraft(saved))
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['positions'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] }),
        queryClient.invalidateQueries({ queryKey: ['managed-talents'] }),
        queryClient.invalidateQueries({ queryKey: ['talent-review-cards'] }),
        queryClient.invalidateQueries({ queryKey: ['successor-pool-talents'] }),
        queryClient.invalidateQueries({ queryKey: ['successor-pool-review-talents'] }),
      ])
    },
  })
  const nominationMutation = useMutation({
    mutationFn: async (command:
      | { type: 'add'; positionId: string; readiness: ReadinessLevel }
      | { type: 'update'; nominationId: string; version: number; positionId?: string; readiness?: ReadinessLevel; crossGb?: boolean; crossFunction?: boolean }
      | { type: 'delete'; nominationId: string; version: number }) => {
      if (command.type === 'add') {
        return createNomination(command.positionId, {
          readiness: command.readiness,
          source_type: 'DROPDOWN',
          talent_id: talentId,
        })
      }
      if (command.type === 'delete') {
        return deleteNomination(command.nominationId, command.version)
      }
      return updateNomination(command.nominationId, {
        version: command.version,
        ...(command.positionId ? { position_id: command.positionId } : {}),
        ...(command.readiness ? { readiness: command.readiness } : {}),
        ...(command.crossGb !== undefined ? { cross_gb: command.crossGb } : {}),
        ...(command.crossFunction !== undefined ? { cross_function: command.crossFunction } : {}),
      })
    },
    onSuccess: async () => {
      await detailQuery.refetch()
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['positions'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] }),
        queryClient.invalidateQueries({ queryKey: ['managed-talents'] }),
        queryClient.invalidateQueries({ queryKey: ['talent-review-cards'] }),
        queryClient.invalidateQueries({ queryKey: ['successor-pool-talents'] }),
        queryClient.invalidateQueries({ queryKey: ['successor-pool-review-talents'] }),
      ])
    },
  })

  useEffect(() => {
    function warnBeforeLeave(event: BeforeUnloadEvent) {
      if (isDirty || updateMutation.isPending) {
        event.preventDefault()
      }
    }
    window.addEventListener('beforeunload', warnBeforeLeave)
    return () => window.removeEventListener('beforeunload', warnBeforeLeave)
  }, [isDirty, updateMutation.isPending])

  function requestClose() {
    if ((isDirty || updateMutation.isPending) && !window.confirm('There are unsaved changes. Close Talent Card anyway?')) {
      return
    }
    navigate(closeTo, { replace: true })
  }

  function updateTalent(field: string, value: string | boolean | null) {
    setDraft((current) =>
      current
        ? { ...current, talent: { ...current.talent, [field]: value } }
        : current,
    )
  }

  function updateAssessment(field: string, value: string | boolean | null) {
    setDraft((current) =>
      current
        ? { ...current, assessment: { ...current.assessment, [field]: value } }
        : current,
    )
  }

  function confirmCareerElementChange(
    field: keyof TalentCardUpdate['assessment'],
    label: string,
    checked: boolean,
  ) {
    const action = checked ? 'enable' : 'disable'
    if (!window.confirm(`Confirm that you want to ${action} “${label}”? This shared assessment affects the person in other Talent Cards and still requires Save changes.`)) {
      return
    }
    updateAssessment(field, checked)
  }

  function updateTracking(
    readiness: ReadinessLevel,
    nominationId: string | null,
    field: Exclude<keyof CalibrationReadinessTrackingData, 'readiness' | 'nomination_id'>,
    value: string | boolean | null,
  ) {
    setDraft((current) => current ? {
      ...current,
      meeting_result: {
        ...current.meeting_result,
        readiness_tracking: (current.meeting_result.readiness_tracking ?? []).map((row) =>
          row.readiness === readiness && row.nomination_id === nominationId
            ? { ...row, [field]: value }
            : row,
        ),
      },
    } : current)
  }

  function canChangePositionAssignments() {
    if (!canWrite || nominationMutation.isPending) {
      return false
    }
    return !isDirty || window.confirm('Save or discard the current Talent Card changes before updating position assignments. Continue and discard the unsaved changes?')
  }

  function addPositionAssignmentFromTracking(readiness: ReadinessLevel, positionId: string) {
    if (!positionId || !canChangePositionAssignments()) {
      return
    }
    nominationMutation.mutate({ type: 'add', positionId, readiness })
  }

  function updatePositionAssignment(
    nominationId: string,
    version: number,
    change: { positionId?: string; readiness?: ReadinessLevel; crossGb?: boolean; crossFunction?: boolean },
  ) {
    if (!canChangePositionAssignments()) {
      return
    }
    nominationMutation.mutate({ type: 'update', nominationId, version, ...change })
  }

  function deletePositionAssignment(nominationId: string, version: number, label: string) {
    if (!canChangePositionAssignments() || !window.confirm(`Remove ${label} from this Talent Card?`)) {
      return
    }
    nominationMutation.mutate({ type: 'delete', nominationId, version })
  }

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (draft && canWrite && isDirty && !updateMutation.isPending) {
      updateMutation.mutate(draft)
    }
  }

  function handleKeyDown(event: React.KeyboardEvent<HTMLElement>) {
    if (event.key === 'Escape') {
      event.preventDefault()
      requestClose()
    }
  }

  const saveError = updateMutation.error instanceof ApiError
    ? updateMutation.error.message
    : updateMutation.isError
      ? 'Save failed. Check the network or refresh and try again.'
      : null
  const nominationError = nominationMutation.error instanceof ApiError
    ? nominationMutation.error.message
    : nominationMutation.isError
      ? 'Position assignment update failed. Refresh and try again.'
      : null

  return (
    <div
      className={[styles.overlay, isPage ? styles.pageOverlay : '', isExpanded ? styles.expandedOverlay : ''].filter(Boolean).join(' ')}
      role={isPage ? undefined : 'presentation'}
      onMouseDown={(event) => {
        if (!isPage && !isExpanded && event.target === event.currentTarget) {
          requestClose()
        }
      }}
    >
      <section
        className={[styles.drawer, isPage ? styles.pageCard : '', isExpanded ? styles.expandedDrawer : ''].filter(Boolean).join(' ')}
        role={isPage ? undefined : 'dialog'}
        aria-modal={isPage ? undefined : true}
        aria-labelledby="talent-card-title"
        data-layout={isPage ? 'page' : isExpanded ? 'expanded' : 'drawer'}
        onKeyDown={handleKeyDown}
      >
        <header className={styles.drawerHeader}>
          <div>
            <h1 id="talent-card-title" className={styles.visuallyHidden}>Talent Card</h1>
            {detailQuery.data && (
              <p className={styles.contextLine}>
                {detailQuery.data.talent.display_name} · {detailQuery.data.position.position_name || 'Unnamed position'}
              </p>
            )}
          </div>
          <div className={styles.headerActions}>
            {!isPage && (
              <button
                className={styles.viewToggleButton}
                type="button"
                aria-label={isExpanded ? 'Restore Talent Card to half screen' : 'Expand Talent Card to full screen'}
                aria-pressed={isExpanded}
                onClick={() => setIsExpanded((current) => !current)}
              >
                {isExpanded ? 'Half screen' : 'Full screen'}
              </button>
            )}

            <button
              ref={closeButtonRef}
              className={[styles.closeButton, isPage ? styles.pageBackButton : ''].filter(Boolean).join(' ')}
              type="button"
              aria-label={isPage ? 'Back to Talent Card' : 'Close Talent Card'}
              onClick={requestClose}
            >
              {isPage ? <span>Back to Talent Card</span> : <span aria-hidden="true">×</span>}
            </button>
          </div>
        </header>


        {!validYear ? (
          <div className={styles.notice} role="alert">
            Invalid year. Select a year from 2000 through 2100 and try again.
          </div>
        ) : detailQuery.isPending || !draft ? (
          <div className={styles.loading} role="status">Loading Talent Card…</div>
        ) : detailQuery.isError || !detailQuery.data ? (
          <div className={styles.notice} role="alert">
            <strong>Unable to load Talent Card</strong>
            <p>The position and incumbent relationship does not exist, or the service is temporarily unavailable.</p>
            <button type="button" onClick={() => void detailQuery.refetch()}>Retry</button>
          </div>
        ) : (
          <form className={styles.cardForm} onSubmit={submit}>
            <div className={styles.cardBody}>
              <section className={styles.nominationHeader} aria-label="Position nomination">
                <span className={styles.nominationLabel}>Position Nomination</span>
                <strong className={styles.nominationContext}>
                  {detailQuery.data.talent.position_nomination || "N/A"}
                </strong>
                <span className={styles.nominationLabel}>Division</span>
                <strong>{detailQuery.data.position.division}</strong>
                <span className={styles.nominationLabel}>Function</span>
                <strong>{detailQuery.data.position.function_name || ''}</strong>
                <span className={styles.nominationSequence} aria-label="Nomination sequence">
                  {detailQuery.data.talent.successor_no || ''}
                </span>
              </section>

              <div className={styles.topGrid}>
                <section className={styles.profilePanel} aria-labelledby="talent-profile-heading">
                  <h2 id="talent-profile-heading">Talent Card</h2>
                  <label className={styles.nameField}>
                    <span>Name</span>
                    <input
                      aria-label="Name"
                      disabled={!canWrite}
                      maxLength={160}
                      value={draft.talent.display_name}
                      onChange={(event) => updateTalent('display_name', event.target.value)}
                    />
                  </label>
                  <div className={styles.profileFields} aria-label="Protected person identifiers">
                    <div className={styles.profileColumn}>
                      <span className={styles.profileMetaField}>Local ID <strong>{detailQuery.data.talent.local_id || "—"}</strong></span>
                      <label><span>Org Unit</span><input aria-label="Org Unit" disabled={!canWrite} maxLength={160} value={draft.talent.org_unit || ''} onChange={(event) => updateTalent('org_unit', nullableText(event.target.value))} /></label>
                      <label><span>Working Location</span><input aria-label="Working Location" disabled={!canWrite} maxLength={80} value={draft.talent.location || ''} onChange={(event) => updateTalent('location', nullableText(event.target.value))} /></label>
                    </div>
                    <div className={[styles.profileColumn, styles.profileColumnBottom].join(' ')}>
                      <span className={styles.profileMetaField}>Age <strong>{detailQuery.data.talent.age || "—"}</strong></span>
                      <label><span>Salary Grade</span><input aria-label="Salary Grade" disabled={!canWrite} maxLength={40} value={draft.talent.grade || ''} onChange={(event) => updateTalent('grade', nullableText(event.target.value))} /></label>
                      <label><span>Position Since</span><input aria-label="Position Since" disabled={!canWrite} type="date" value={draft.talent.current_position_since || ''} onChange={(event) => updateTalent('current_position_since', event.target.value || null)} /></label>
                    </div>
                  </div>
                </section>

                <div className={styles.detailStack}>
                  <section className={styles.workHistorySummary} aria-labelledby="working-history-heading">
                    <div className={styles.sectionBanner}>
                      <h2 id="working-history-heading">Working History</h2>
                    </div>
                    <p>{detailQuery.data.talent.working_history || workHistorySummary(draft)}</p>
                  </section>

                  <section className={styles.commentsPanel} aria-labelledby="comments-heading">
                    <div className={styles.sectionBanner}>
                      <h2 id="comments-heading">SPL Comment</h2>
                      {!canWrite && <span>Read-only</span>}
                    </div>
                    <label><span>Competency &amp; Leadership</span><textarea aria-label="Competency & Leadership" disabled={!canWrite} rows={1} maxLength={5000} value={draft.assessment.competency_leadership || ''} onChange={(event) => updateAssessment('competency_leadership', nullableText(event.target.value))} /></label>
                    <label><span>Potential &amp; Willingness</span><textarea aria-label="Potential & Willingness" disabled={!canWrite} rows={1} maxLength={5000} value={draft.assessment.potential_willingness || ''} onChange={(event) => updateAssessment('potential_willingness', nullableText(event.target.value))} /></label>
                    <fieldset className={styles.careerElements}>
                      <legend>Career Elements</legend>
                      {([
                        ['cross_division', 'Cross-Division'],
                        ['cross_function', 'Cross-Function'],
                        ['international_experience', 'International'],
                        ['leadership_experience', 'Leadership'],
                        ['project_experience', 'Project'],
                      ] as const).map(([field, label]) => (
                        <label key={field}>
                          <input
                            aria-label={label}
                            type="checkbox"
                            disabled={!canWrite}
                            checked={draft.assessment[field] === true}
                            onChange={(event) =>
                              confirmCareerElementChange(field, label, event.target.checked)
                            }
                          />
                          <span>{label}</span>
                        </label>
                      ))}
                    </fieldset>
                    <label><span>Career Element Notes</span><textarea aria-label="Career Element Notes" disabled={!canWrite} rows={1} maxLength={5000} value={draft.assessment.movement_notes || ''} onChange={(event) => updateAssessment('movement_notes', nullableText(event.target.value))} /></label>
                  </section>

                  <aside className={styles.checkPanel} aria-labelledby="talent-readiness-check-heading">
                    <div className={styles.checkBanner}>
                      <h2 id="talent-readiness-check-heading">Talent Readiness Check</h2>
                    </div>
                    <table className={styles.checkTable} aria-label="Talent readiness check results">
                      <thead>
                        <tr>
                          {talentCheckRows(detailQuery.data).map((check) => (
                            <th key={check.code} scope="col">
                              <span>{check.label}</span>
                              {check.message && <small>{check.message}</small>}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        <tr>
                          {talentCheckRows(detailQuery.data).map((check) => (
                            <td key={check.code} data-status={check.value}>{check.value}</td>
                          ))}
                        </tr>
                      </tbody>
                    </table>
                  </aside>
                </div>

              </div>


              <section className={styles.trackingPanel} aria-labelledby="tracking-heading">
                <h2 id="tracking-heading" className={styles.visuallyHidden}>Succession readiness tracking</h2>
                {nominationError && <p className={styles.assignmentError} role="alert">{nominationError}</p>}

                <div className={styles.trackingViewport}>
                  <table className={styles.trackingTable}>
                    <thead>
                      <tr>
                        <th scope="col">Readiness Level</th>
                        <th scope="col">Successor for Position</th>
                        <th scope="col">Next Step Development</th>
                        <th scope="col">Cross-GB</th>
                        <th scope="col">Cross-function</th>
                        <th scope="col">Position Mapping</th>
                        <th scope="col">Year of Movement(plan)</th>
                        <th scope="col">Follow Up Action</th>
                        <th scope="col">Responsible</th>
                        <th scope="col">Tracking Time</th>
                      </tr>
                    </thead>
                    <tbody>
                      {READINESS_POSITION_ROWS.map(({ readiness, trackingLabel: rowLabel }) => {
                        const assignments = (detailQuery.data.talent_nominations ?? []).filter(
                          (item) => item.readiness === readiness,
                        )
                        const selectedPositionIds = new Set(assignments.map((item) => item.position_id))
                        const trackingByNomination = new Map(
                          (draft.meeting_result.readiness_tracking ?? [])
                            .filter((row) => row.readiness === readiness && row.nomination_id)
                            .map((row) => [row.nomination_id, row]),
                        )
                        const standaloneTracking = (draft.meeting_result.readiness_tracking ?? [])
                          .find((row) => row.readiness === readiness && !row.nomination_id)
                        const fieldLabel = (label: string, assignment: typeof assignments[number]) =>
                          `${rowLabel} ${label}${assignments.length > 1 ? ` for ${positionLabel(assignment)}` : ''}`
                        const trackingEntries: Array<{
                          key: string
                          assignment: (typeof assignments)[number] | null
                          tracking: CalibrationReadinessTrackingData
                        }> = assignments.length
                          ? assignments.flatMap((assignment) => {
                              const tracking = trackingByNomination.get(assignment.id)
                              return tracking
                                ? [{ key: assignment.id, assignment, tracking }]
                                : []
                            })
                          : standaloneTracking
                            ? [{ key: readiness, assignment: null, tracking: standaloneTracking }]
                            : []
                        const trackingFieldLabel = (
                          label: string,
                          entry: (typeof trackingEntries)[number],
                        ) => entry.assignment
                          ? fieldLabel(label, entry.assignment)
                          : `${rowLabel} ${label}`

                        return (
                          <tr key={readiness}>
                            <th scope="row">{rowLabel}</th>
                            <td>
                              <div className={styles.trackingSuccessor}>
                                {assignments.map((assignment) => (
                                  <div key={assignment.id} className={styles.trackingAssignment}>
                                    <PositionSearch
                                      label={`${rowLabel} successor position ${positionLabel(assignment)}`}
                                      value={{ id: assignment.position_id, label: positionLabel(assignment) }}
                                      disabled={!canWrite || nominationMutation.isPending}
                                      excludedIds={selectedPositionIds}
                                      onSelect={(positionId) => updatePositionAssignment(
                                        assignment.id,
                                        assignment.version,
                                        { positionId },
                                      )}
                                    />
                                    {canWrite && (
                                      <button
                                        type="button"
                                        className={styles.trackingRemove}
                                        aria-label={`Remove ${positionLabel(assignment)} from ${rowLabel}`}
                                        disabled={nominationMutation.isPending}
                                        onClick={() => deletePositionAssignment(
                                          assignment.id,
                                          assignment.version,
                                          positionLabel(assignment),
                                        )}
                                      >
                                        Remove
                                      </button>
                                    )}
                                  </div>
                                ))}
                                {canWrite && (
                                  <PositionSearch
                                    label={`Add successor position for ${rowLabel}`}
                                    disabled={nominationMutation.isPending}
                                    excludedIds={selectedPositionIds}
                                    onSelect={(positionId) => addPositionAssignmentFromTracking(
                                      readiness,
                                      positionId,
                                    )}
                                  />
                                )}
                                {!assignments.length && !canWrite && <span>—</span>}
                              </div>
                            </td>
                            <td>
                              <div className={styles.trackingLinkedFields}>
                                {trackingEntries.map((entry) => (
                                  <textarea
                                    key={entry.key}
                                    aria-label={trackingFieldLabel('next step development', entry)}
                                    disabled={!canWrite}
                                    rows={2}
                                    maxLength={5000}
                                    value={entry.tracking.next_step_development || ''}
                                    onChange={(event) => updateTracking(
                                      readiness,
                                      entry.tracking.nomination_id,
                                      'next_step_development',
                                      nullableText(event.target.value),
                                    )}
                                  />
                                ))}
                              </div>
                            </td>
                            <td className={styles.trackingBooleanCell}>
                              <div className={styles.trackingLinkedFields}>
                                {trackingEntries.map((entry) => (
                                  <input
                                    key={entry.key}
                                    aria-label={trackingFieldLabel('Cross-GB', entry)}
                                    type="checkbox"
                                    disabled={!canWrite}
                                    checked={entry.tracking.cross_gb ?? false}
                                    onChange={(event) => updateTracking(
                                      readiness,
                                      entry.tracking.nomination_id,
                                      'cross_gb',
                                      event.target.checked,
                                    )}
                                  />
                                ))}
                              </div>
                            </td>
                            <td className={styles.trackingBooleanCell}>
                              <div className={styles.trackingLinkedFields}>
                                {trackingEntries.map((entry) => (
                                  <input
                                    key={entry.key}
                                    aria-label={trackingFieldLabel('Cross-function', entry)}
                                    type="checkbox"
                                    disabled={!canWrite}
                                    checked={entry.tracking.cross_function ?? false}
                                    onChange={(event) => updateTracking(
                                      readiness,
                                      entry.tracking.nomination_id,
                                      'cross_function',
                                      event.target.checked,
                                    )}
                                  />
                                ))}
                              </div>
                            </td>
                            <td>
                              <div className={styles.trackingLinkedFields}>
                                {trackingEntries.map((entry) => (
                                  <textarea
                                    key={entry.key}
                                    aria-label={trackingFieldLabel('position mapping', entry)}
                                    disabled={!canWrite}
                                    rows={2}
                                    maxLength={5000}
                                    value={entry.tracking.position_mapping || ''}
                                    onChange={(event) => updateTracking(
                                      readiness,
                                      entry.tracking.nomination_id,
                                      'position_mapping',
                                      nullableText(event.target.value),
                                    )}
                                  />
                                ))}
                              </div>
                            </td>
                            <td>
                              <div className={styles.trackingLinkedFields}>
                                {trackingEntries.map((entry) => (
                                  <select
                                    key={entry.key}
                                    aria-label={trackingFieldLabel('year of movement', entry)}
                                    disabled={!canWrite}
                                    value={entry.tracking.movement_year || ''}
                                    onChange={(event) => updateTracking(
                                      readiness,
                                      entry.tracking.nomination_id,
                                      'movement_year',
                                      event.target.value || null,
                                    )}
                                  >
                                    <option value="">Select a year</option>
                                    {['2026', '2027', '2028', '2029', '2030'].map((movementYear) => (
                                      <option key={movementYear} value={movementYear}>{movementYear}</option>
                                    ))}
                                    <option value="2030_ONWARD">2030 onward</option>
                                  </select>
                                ))}
                              </div>
                            </td>
                            <td>
                              <div className={styles.trackingLinkedFields}>
                                {trackingEntries.map((entry) => (
                                  <textarea
                                    key={entry.key}
                                    aria-label={trackingFieldLabel('follow up action', entry)}
                                    disabled={!canWrite}
                                    rows={2}
                                    maxLength={5000}
                                    value={entry.tracking.follow_up_action || ''}
                                    onChange={(event) => updateTracking(
                                      readiness,
                                      entry.tracking.nomination_id,
                                      'follow_up_action',
                                      nullableText(event.target.value),
                                    )}
                                  />
                                ))}
                              </div>
                            </td>
                            <td>
                              <div className={styles.trackingLinkedFields}>
                                {trackingEntries.map((entry) => (
                                  <input
                                    key={entry.key}
                                    aria-label={trackingFieldLabel('responsible', entry)}
                                    disabled={!canWrite}
                                    maxLength={160}
                                    value={entry.tracking.responsible || ''}
                                    onChange={(event) => updateTracking(
                                      readiness,
                                      entry.tracking.nomination_id,
                                      'responsible',
                                      nullableText(event.target.value),
                                    )}
                                  />
                                ))}
                              </div>
                            </td>
                            <td>
                              <div className={styles.trackingLinkedFields}>
                                {trackingEntries.map((entry) => (
                                  <input
                                    key={entry.key}
                                    aria-label={trackingFieldLabel('tracking time', entry)}
                                    disabled={!canWrite}
                                    maxLength={160}
                                    value={entry.tracking.tracking_time || ''}
                                    onChange={(event) => updateTracking(
                                      readiness,
                                      entry.tracking.nomination_id,
                                      'tracking_time',
                                      nullableText(event.target.value),
                                    )}
                                  />
                                ))}
                              </div>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>

            <footer className={styles.drawerFooter}>
              <p aria-live="polite">
                {updateMutation.isPending ? 'Saving changes…' : updateMutation.isSuccess ? 'Saved; Dashboard and Administration data refreshed.' : isDirty ? 'Unsaved changes.' : canWrite ? 'All changes saved.' : 'Your current role has read-only access.'}
              </p>
              <div>
                <button type="button" className={styles.secondaryButton} onClick={requestClose}>
                  {isPage ? 'Back to Talent Card' : 'Close'}
                </button>
                <button type="submit" className={styles.saveButton} disabled={!canWrite || !isDirty || updateMutation.isPending}>
                  {updateMutation.isPending ? 'Saving…' : 'Save changes'}
                </button>
              </div>
              {saveError && <p className={styles.saveError} role="alert">{saveError}</p>}
            </footer>
          </form>
        )}
      </section>
    </div>
  )
}
