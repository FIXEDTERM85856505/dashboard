import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useAuth } from '../auth/authState'
import { ApiError } from '../api/client'
import {
  getTalentCard,
  saveTalentCard,
  type CalibrationDetail,
  type CalibrationReadinessTrackingData,
  type TalentCardUpdate,
} from '../api/calibration'
import { getPositions, type PositionListItem, type ReadinessLevel } from '../api/dashboard'
import { createNomination, deleteNomination, updateNomination } from '../api/nominations'
import styles from './TalentCardDrawer.module.css'

function toDraft(detail: CalibrationDetail): TalentCardUpdate {
  return {
    talent: {
      version: detail.talent.version,
      display_name: detail.talent.display_name,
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
      readiness_tracking: detail.meeting_result.readiness_tracking ?? [
        { readiness: 'READY_NOW', next_step_development: null, cross_gb: null, cross_function: null, position_mapping_id: null, movement_year: null, follow_up_action: null, responsible: null, tracking_time: null },
        { readiness: 'READY_2_3_YEARS', next_step_development: null, cross_gb: null, cross_function: null, position_mapping_id: null, movement_year: null, follow_up_action: null, responsible: null, tracking_time: null },
        { readiness: 'READY_3_PLUS_YEARS', next_step_development: null, cross_gb: null, cross_function: null, position_mapping_id: null, movement_year: null, follow_up_action: null, responsible: null, tracking_time: null },
      ],
    },
  }
}

function nullableText(value: string): string | null {
  const trimmed = value.trim()
  return trimmed || null
}

type ProfileGender = 'male' | 'female' | 'unspecified'

function profileGenderFromName(displayName: string): ProfileGender {
  const name = displayName.trim()
  if (/^(?:mr|mrt)\.?\s+/i.test(name)) {
    return 'male'
  }
  if (/^(?:mrs|mrss|ms)\.?\s+/i.test(name)) {
    return 'female'
  }
  return 'unspecified'
}

function withGenderTitle(displayName: string, gender: ProfileGender): string {
  void gender
  return displayName.trim()
}


function readinessLabel(readiness: string | undefined): string {
  switch (readiness) {
    case 'READY_NOW':
      return 'Ready-Now'
    case 'READY_2_3_YEARS':
      return '2–3 years'
    case 'READY_3_PLUS_YEARS':
      return '3 years+'
    default:
      return 'Incumbent'
  }
}

type MeetingResultField =
  | 'ready_now_result'
  | 'ready_2_3_result'
  | 'ready_3_5_result'

const READINESS_POSITION_ROWS: Array<{
  readiness: ReadinessLevel
  label: string
  trackingLabel: string
  noteField: MeetingResultField
}> = [
  { readiness: 'READY_NOW', label: 'Ready-Now for position', trackingLabel: 'Ready-Now', noteField: 'ready_now_result' },
  { readiness: 'READY_2_3_YEARS', label: '2–3 yrs ready for position', trackingLabel: '2–3 yrs ready', noteField: 'ready_2_3_result' },
  { readiness: 'READY_3_PLUS_YEARS', label: '3–5 yrs ready for position', trackingLabel: '3–5 yrs ready', noteField: 'ready_3_5_result' },
]

function positionLabel(position: Pick<PositionListItem, 'position_code' | 'position_name'>) {
  return position.position_name || position.position_code
}

function checkStatusLabel(status: string | undefined): string {
  switch (status) {
    case 'MEET':
      return 'Meet'
    case 'NOT_MEET':
      return 'Not meet'
    case 'WARNING':
      return 'Warning'
    default:
      return 'Not available'
  }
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
      label: 'Readiness Pool',
      value: readinessLabel(detail.nominations[0]?.readiness).replace('Ready-Now', 'Ready-now'),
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
}

export function TalentCardDrawer({
  presentation = 'drawer',
  closeTo = '/',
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
  const detailQuery = useQuery({
    queryKey: ['talent-card-detail', positionId, talentId, year],
    queryFn: ({ signal }) => getTalentCard(positionId, talentId, year, signal),
    enabled: Boolean(positionId && talentId && validYear),
    retry: false,
  })
  const positionOptionsQuery = useQuery({
    queryKey: ['talent-card-position-options'],
    queryFn: ({ signal }) => getPositions({
      q: '',
      positionLevel: '',
      division: '',
      functionName: '',
      location: '',
      vacancyRisk: '',
      readiness: '',
    }, 1, 100, signal),
    enabled: validYear,
    retry: false,
  })
  const baseDraft = useMemo(
    () => (detailQuery.data ? toDraft(detailQuery.data) : null),
    [detailQuery.data],
  )
  const [draft, setDraft] = useState<TalentCardUpdate | null>(null)
  const [newPositionIds, setNewPositionIds] = useState<Record<ReadinessLevel, string>>({
    READY_NOW: '',
    READY_2_3_YEARS: '',
    READY_3_PLUS_YEARS: '',
  })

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
  const selectedGender = draft
    ? profileGenderFromName(draft.talent.display_name)
    : 'unspecified'
  const updateMutation = useMutation({
    mutationFn: (value: TalentCardUpdate) =>
      saveTalentCard(positionId, talentId, year, value),
    onSuccess: async (saved) => {
      queryClient.setQueryData(['talent-card-detail', positionId, talentId, year], saved)
      setDraft(toDraft(saved))
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['positions'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] }),
        queryClient.invalidateQueries({ queryKey: ['managed-talents'] }),
        queryClient.invalidateQueries({ queryKey: ['talent-review-cards'] }),
      ])
    },
  })
  const nominationMutation = useMutation({
    mutationFn: async (command:
      | { type: 'add'; positionId: string; readiness: ReadinessLevel }
      | { type: 'update'; nominationId: string; version: number; positionId?: string; readiness?: ReadinessLevel }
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
      })
    },
    onSuccess: async () => {
      await detailQuery.refetch()
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['positions'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] }),
        queryClient.invalidateQueries({ queryKey: ['managed-talents'] }),
        queryClient.invalidateQueries({ queryKey: ['talent-review-cards'] }),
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

  function updatePosition(field: string, value: string | number | null) {
    setDraft((current) =>
      current
        ? { ...current, position: { ...current.position, [field]: value } }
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

  function updateResult(field: string, value: string | null) {
    setDraft((current) =>
      current
        ? { ...current, meeting_result: { ...current.meeting_result, [field]: value } }
        : current,
    )
  }

  function updateTracking(
    readiness: ReadinessLevel,
    field: Exclude<keyof CalibrationReadinessTrackingData, 'readiness'>,
    value: string | boolean | null,
  ) {
    setDraft((current) => current ? {
      ...current,
      meeting_result: {
        ...current.meeting_result,
        readiness_tracking: (current.meeting_result.readiness_tracking ?? []).map((row) =>
          row.readiness === readiness ? { ...row, [field]: value } : row,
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

  function addPositionAssignment(readiness: ReadinessLevel) {
    const selectedPositionId = newPositionIds[readiness]
    if (!selectedPositionId || !canChangePositionAssignments()) {
      return
    }
    nominationMutation.mutate(
      { type: 'add', positionId: selectedPositionId, readiness },
      { onSuccess: () => setNewPositionIds((current) => ({ ...current, [readiness]: '' })) },
    )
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
    change: { positionId?: string; readiness?: ReadinessLevel },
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
      className={[styles.overlay, isPage ? styles.pageOverlay : ''].filter(Boolean).join(' ')}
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
            <h1 id="talent-card-title">Talent Card</h1>
            {detailQuery.data && (
              <p className={styles.contextLine}>
                {detailQuery.data.talent.display_name} · {detailQuery.data.position.position_code} · {detailQuery.data.position.position_name || 'Unnamed position'}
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
              aria-label={isPage ? 'Back to people' : 'Close Talent Card'}
              onClick={requestClose}
            >
              {isPage ? <span>Back to people</span> : <span aria-hidden="true">×</span>}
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
                  {detailQuery.data.position.position_name
                    ? `2027 ready for ${detailQuery.data.position.position_name}`
                    : ''}
                </strong>
                <span className={styles.nominationLabel}>Division</span>
                <strong>{detailQuery.data.position.division}</strong>
                <span className={styles.nominationLabel}>Function</span>
                <strong>{detailQuery.data.position.function_name || ''}</strong>
                <span className={styles.nominationSequence} aria-label="Nomination sequence" />
              </section>

              <div className={styles.topGrid}>
                <section className={styles.profilePanel} aria-labelledby="talent-profile-heading">
                  <h2 id="talent-profile-heading">Talent profile</h2>
                  <label className={styles.nameField}>
                    <span>Name</span>
                    <input
                      aria-label="Name"
                      disabled={!canWrite}
                      maxLength={160}
                      value={draft.talent.display_name}
                      onChange={(event) => updateTalent('display_name', event.target.value)}
                    />
                    <span
                      className={styles.profileAvatar}
                      role="img"
                      aria-label={`Profile avatar placeholder; ${selectedGender === 'unspecified' ? 'gender is not recorded' : `${selectedGender} gender selected`}`}
                    >
                      {selectedGender !== 'female' && <span className={`${styles.singleGender} ${styles.male}`}>
                        <svg viewBox="0 0 64 82" aria-hidden="true">
                          <circle className={styles.genderSymbolShape} cx="32" cy="24" r="19" />
                          <path className={styles.genderSymbolShape} d="M32 43V69" />
                          <path className={styles.genderSymbolShape} d="M19 60L32 74L45 60" />
                        </svg>
                      </span>}
                      {selectedGender !== 'male' && <span className={`${styles.singleGender} ${styles.female}`}>
                        <svg viewBox="0 0 64 82" aria-hidden="true">
                          <circle className={styles.genderSymbolShape} cx="32" cy="24" r="19" />
                          <path className={styles.genderSymbolShape} d="M32 43V76" />
                          <path className={styles.genderSymbolShape} d="M18 61H46" />
                        </svg>
                      </span>}
                    </span>
                    <select
                      aria-label="Gender title"
                      className={styles.genderTitle}
                      disabled={!canWrite}
                      value={selectedGender}
                      onChange={(event) => updateTalent(
                        'display_name',
                        withGenderTitle(draft.talent.display_name, event.target.value as ProfileGender),
                      )}
                    >
                      <option value="unspecified">Gender not specified</option>
                      <option value="male">Male — Mr / Mrt</option>
                      <option value="female">Female — Mrs / Mrss / Ms</option>
                    </select>
                  </label>
                  <div className={styles.protectedMeta} aria-label="Protected person identifiers">
                    <span>Local ID <strong>Protected</strong></span>
                    <span>Age <strong>Not collected</strong></span>
                  </div>
                  <div className={styles.profileDivider} aria-hidden="true" />
                  <h3>Organizational Information</h3>
                  <div className={styles.profileFields}>
                    <label><span>Talent division</span><input aria-label="Talent division" disabled={!canWrite} maxLength={50} value={draft.talent.division || ''} onChange={(event) => updateTalent('division', nullableText(event.target.value))} /></label>
                    <label><span>Salary grade</span><input aria-label="Salary grade" disabled={!canWrite} maxLength={40} value={draft.talent.grade || ''} onChange={(event) => updateTalent('grade', nullableText(event.target.value))} /></label>
                    <label><span>Talent function</span><input aria-label="Talent function" disabled={!canWrite} maxLength={80} value={draft.talent.function_name || ''} onChange={(event) => updateTalent('function_name', nullableText(event.target.value))} /></label>
                    <label><span>Talent location</span><input aria-label="Talent location" disabled={!canWrite} maxLength={80} value={draft.talent.location || ''} onChange={(event) => updateTalent('location', nullableText(event.target.value))} /></label>
                    <label className={styles.retainField}><span>Key to retain</span><input aria-label="Key to retain" type="checkbox" disabled={!canWrite} checked={draft.talent.key_to_retain === true} onChange={(event) => updateTalent('key_to_retain', event.target.checked)} /><em>{draft.talent.key_to_retain ? 'Yes' : 'No'}</em></label>
                  </div>
                  <div className={styles.profileDivider} aria-hidden="true" />
                  <h3>Position Information</h3>
                  <div className={styles.profileFields}>
                    <label className={styles.positionNameField}><span>Position name</span><input aria-label="Position name" disabled={!canWrite} maxLength={200} value={draft.position.position_name || ''} onChange={(event) => updatePosition('position_name', nullableText(event.target.value))} /></label>
                    <label><span>Position level</span><input aria-label="Position level" disabled={!canWrite} maxLength={40} value={draft.position.position_level || ''} onChange={(event) => updatePosition('position_level', nullableText(event.target.value))} /></label>
                    <label><span>Position division</span><input aria-label="Position division" disabled={!canWrite} maxLength={50} value={draft.position.division} onChange={(event) => updatePosition('division', event.target.value)} /></label>
                    <label><span>Position function</span><input aria-label="Position function" disabled={!canWrite} maxLength={80} value={draft.position.function_name || ''} onChange={(event) => updatePosition('function_name', nullableText(event.target.value))} /></label>
                    <label><span>Position location</span><input aria-label="Position location" disabled={!canWrite} maxLength={80} value={draft.position.location || ''} onChange={(event) => updatePosition('location', nullableText(event.target.value))} /></label>
                    <label className={styles.positionSinceField}><span>Position since</span><input aria-label="Position since" disabled={!canWrite} type="date" value={draft.talent.current_position_since || ''} onChange={(event) => updateTalent('current_position_since', event.target.value || null)} /></label>
                    <label><span>Span of control</span><input aria-label="Span of control" disabled={!canWrite} inputMode="numeric" min="0" max="100000" type="number" value={draft.position.span_of_control ?? ''} onChange={(event) => updatePosition('span_of_control', event.target.value === '' ? null : Number(event.target.value))} /></label>
                    <label><span>Seniority</span><input aria-label="Seniority" disabled={!canWrite} maxLength={30} value={draft.talent.tenure_count || ''} onChange={(event) => updateTalent('tenure_count', nullableText(event.target.value))} /></label>
                    <div className={styles.workHistorySummary}>
                      <span>Work history</span>
                      <p>{workHistorySummary(draft)}</p>
                    </div>
                  </div>
                </section>

                <section className={styles.commentsPanel} aria-labelledby="comments-heading">
                  <div className={styles.sectionBanner}>
                    <h2 id="comments-heading">Comments from SPL form</h2>
                    {!canWrite && <span>Read-only</span>}
                  </div>
                  <label><span>Competency &amp; Leadership</span><textarea aria-label="Competency & Leadership" disabled={!canWrite} rows={4} maxLength={5000} value={draft.assessment.competency_leadership || ''} onChange={(event) => updateAssessment('competency_leadership', nullableText(event.target.value))} /></label>
                  <label><span>Potential &amp; Willingness</span><textarea aria-label="Potential & Willingness" disabled={!canWrite} rows={4} maxLength={5000} value={draft.assessment.potential_willingness || ''} onChange={(event) => updateAssessment('potential_willingness', nullableText(event.target.value))} /></label>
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
                  <label><span>Movement notes</span><textarea aria-label="Movement notes" disabled={!canWrite} rows={3} maxLength={5000} value={draft.assessment.movement_notes || ''} onChange={(event) => updateAssessment('movement_notes', nullableText(event.target.value))} /></label>
                </section>

              </div>

              <aside className={styles.checkPanel} aria-labelledby="talent-checks-heading">
                <div className={styles.checkBanner}>
                  <h2 id="talent-checks-heading">Talent checks</h2>
                </div>
                <table className={styles.checkTable} aria-label="Talent check results">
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

              <section className={styles.meetingPanel} aria-labelledby="meeting-heading">
                <div className={styles.meetingBanner}>
                  <div><h2 id="meeting-heading">Calibration Meeting Result</h2></div>
                  {isSubmitted && <strong>Submitted — read-only</strong>}
                </div>
                <div className={styles.resultRows}>
                  {READINESS_POSITION_ROWS.map(({ readiness, label, noteField }) => {
                    const assignments = (detailQuery.data.talent_nominations ?? []).filter(
                      (nomination) => nomination.readiness === readiness,
                    )
                    const selectedPositionIds = new Set(assignments.map((item) => item.position_id))
                    return (
                      <section key={readiness} className={styles.positionAssignmentRow} aria-label={label}>
                        <h3>{label}</h3>
                        <div className={styles.positionAssignmentContent}>
                          <div className={styles.assignmentList}>
                            {assignments.map((assignment) => (
                              <article key={assignment.id} className={styles.assignmentItem}>
                                <strong>{assignment.position_name || assignment.position_code}</strong>
                                <span>{assignment.position_code} · {assignment.division}{assignment.function_name ? ` / ${assignment.function_name}` : ''} · {assignment.location || '—'}</span>
                                {canWrite && <div className={styles.assignmentActions}>
                                  <label>
                                    <span className={styles.visuallyHidden}>Change position for {assignment.position_code}</span>
                                    <select
                                      aria-label={`Change position for ${assignment.position_code}`}
                                      disabled={nominationMutation.isPending}
                                      value={assignment.position_id}
                                      onChange={(event) => updatePositionAssignment(
                                        assignment.id,
                                        assignment.version,
                                        { positionId: event.target.value },
                                      )}
                                    >
                                      {(positionOptionsQuery.data?.items ?? []).map((position) => (
                                        <option key={position.id} value={position.id}>{positionLabel(position)} · {position.position_code}</option>
                                      ))}
                                    </select>
                                  </label>
                                  <label>
                                    <span className={styles.visuallyHidden}>Change readiness for {assignment.position_code}</span>
                                    <select
                                      aria-label={`Change readiness for ${assignment.position_code}`}
                                      disabled={nominationMutation.isPending}
                                      value={assignment.readiness}
                                      onChange={(event) => updatePositionAssignment(
                                        assignment.id,
                                        assignment.version,
                                        { readiness: event.target.value as ReadinessLevel },
                                      )}
                                    >
                                      {READINESS_POSITION_ROWS.map((option) => (
                                        <option key={option.readiness} value={option.readiness}>{option.label}</option>
                                      ))}
                                    </select>
                                  </label>
                                  <button type="button" aria-label={`Remove ${assignment.position_code}`} disabled={nominationMutation.isPending} onClick={() => deletePositionAssignment(assignment.id, assignment.version, assignment.position_code)}>Remove</button>
                                </div>}
                              </article>
                            ))}
                          </div>
                          {canWrite && <div className={styles.addPositionAssignment}>
                            <label>
                              <span>Add position</span>
                              <select
                                aria-label={`Add position for ${label}`}
                                disabled={nominationMutation.isPending || positionOptionsQuery.isPending}
                                value={newPositionIds[readiness]}
                                onChange={(event) => setNewPositionIds((current) => ({ ...current, [readiness]: event.target.value }))}
                              >
                                <option value="">Select a position</option>
                                {(positionOptionsQuery.data?.items ?? []).map((position) => (
                                  <option key={position.id} value={position.id} disabled={selectedPositionIds.has(position.id)}>{positionLabel(position)} · {position.position_code}</option>
                                ))}
                              </select>
                            </label>
                            <button type="button" aria-label={`Add ${label}`} disabled={!newPositionIds[readiness] || nominationMutation.isPending} onClick={() => addPositionAssignment(readiness)}>Add</button>
                          </div>}
                          <label className={styles.resultNote}>
                            <span>Meeting note</span>
                            <textarea aria-label={`${label} meeting note`} disabled={!canWrite} rows={3} maxLength={5000} value={draft.meeting_result[noteField] || ''} onChange={(event) => updateResult(noteField, nullableText(event.target.value))} />
                          </label>
                        </div>
                      </section>
                    )
                  })}
                </div>
                {nominationError && <p className={styles.assignmentError} role="alert">{nominationError}</p>}
              </section>

              <section className={styles.trackingPanel} aria-labelledby="tracking-heading">
                <h2 id="tracking-heading" className={styles.visuallyHidden}>Succession readiness tracking</h2>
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
                      {(draft.meeting_result.readiness_tracking ?? []).map((trackingRow) => {
                        const assignments = (detailQuery.data.talent_nominations ?? []).filter(
                          (item) => item.readiness === trackingRow.readiness,
                        )
                        const selectedPositionIds = new Set(assignments.map((item) => item.position_id))
                        const rowLabel = trackingRow.readiness === 'READY_NOW'
                          ? 'Ready-Now'
                          : trackingRow.readiness === 'READY_2_3_YEARS' ? '2–3 yrs ready' : '3–5 yrs ready'
                        return (
                          <tr key={trackingRow.readiness}>
                            <th scope="row">{rowLabel}</th>
                            <td>
                              <div className={styles.trackingSuccessor}>
                                {assignments.map((assignment) => (
                                  <div key={assignment.id} className={styles.trackingAssignment}>
                                    <select
                                      aria-label={`${rowLabel} successor position ${assignment.position_code}`}
                                      disabled={!canWrite || nominationMutation.isPending}
                                      value={assignment.position_id}
                                      onChange={(event) => updatePositionAssignment(
                                        assignment.id,
                                        assignment.version,
                                        { positionId: event.target.value },
                                      )}
                                    >
                                      {(positionOptionsQuery.data?.items ?? []).map((position) => (
                                        <option key={position.id} value={position.id}>{positionLabel(position)}</option>
                                      ))}
                                    </select>
                                    <select
                                      aria-label={`Move ${assignment.position_code} to readiness`}
                                      className={styles.trackingReadiness}
                                      disabled={!canWrite || nominationMutation.isPending}
                                      value={assignment.readiness}
                                      onChange={(event) => updatePositionAssignment(
                                        assignment.id,
                                        assignment.version,
                                        { readiness: event.target.value as ReadinessLevel },
                                      )}
                                    >
                                      {READINESS_POSITION_ROWS.map((option) => (
                                        <option key={option.readiness} value={option.readiness}>{option.trackingLabel}</option>
                                      ))}
                                    </select>
                                    {canWrite && (
                                      <button
                                        type="button"
                                        className={styles.trackingRemove}
                                        aria-label={`Remove ${assignment.position_code} from ${rowLabel}`}
                                        disabled={nominationMutation.isPending}
                                        onClick={() => deletePositionAssignment(assignment.id, assignment.version, assignment.position_code)}
                                      >
                                        Remove
                                      </button>
                                    )}
                                  </div>
                                ))}
                                {canWrite && (
                                  <select
                                    aria-label={`Add successor position for ${rowLabel}`}
                                    className={styles.trackingAdd}
                                    disabled={nominationMutation.isPending || positionOptionsQuery.isPending}
                                    value=""
                                    onChange={(event) => addPositionAssignmentFromTracking(
                                      trackingRow.readiness,
                                      event.target.value,
                                    )}
                                  >
                                    <option value="">Add a position</option>
                                    {(positionOptionsQuery.data?.items ?? []).map((position) => (
                                      <option key={position.id} value={position.id} disabled={selectedPositionIds.has(position.id)}>{positionLabel(position)}</option>
                                    ))}
                                  </select>
                                )}
                                {!assignments.length && !canWrite && <span>—</span>}
                              </div>
                            </td>
                            <td>
                              <div className={styles.trackingLinkedFields}>
                                {assignments.map((assignment) => (
                                  <textarea
                                    key={assignment.id}
                                    aria-label={`${rowLabel} next step development${assignments.length > 1 ? ` for ${assignment.position_code}` : ''}`}
                                    disabled={!canWrite}
                                    rows={3}
                                    maxLength={5000}
                                    value={trackingRow.next_step_development || ""}
                                    onChange={(event) => updateTracking(trackingRow.readiness, 'next_step_development', nullableText(event.target.value))}
                                  />
                                ))}
                              </div>
                            </td>
                            <td className={styles.trackingBooleanCell}>
                              <div className={styles.trackingLinkedFields}>
                                {assignments.map((assignment) => (
                                  <input
                                    key={assignment.id}
                                    aria-label={`${rowLabel} Cross-GB${assignments.length > 1 ? ` for ${assignment.position_code}` : ''}`}
                                    type="checkbox"
                                    disabled={!canWrite}
                                    checked={trackingRow.cross_gb === true}
                                    onChange={(event) => updateTracking(trackingRow.readiness, 'cross_gb', event.target.checked)}
                                  />
                                ))}
                              </div>
                            </td>
                            <td className={styles.trackingBooleanCell}>
                              <div className={styles.trackingLinkedFields}>
                                {assignments.map((assignment) => (
                                  <input
                                    key={assignment.id}
                                    aria-label={`${rowLabel} Cross-function${assignments.length > 1 ? ` for ${assignment.position_code}` : ''}`}
                                    type="checkbox"
                                    disabled={!canWrite}
                                    checked={trackingRow.cross_function === true}
                                    onChange={(event) => updateTracking(trackingRow.readiness, 'cross_function', event.target.checked)}
                                  />
                                ))}
                              </div>
                            </td>
                            <td><select aria-label={`${rowLabel} position mapping`} disabled={!canWrite || positionOptionsQuery.isPending} value={trackingRow.position_mapping_id || ''} onChange={(event) => updateTracking(trackingRow.readiness, 'position_mapping_id', event.target.value || null)}><option value="">Select a position</option>{(positionOptionsQuery.data?.items ?? []).map((position) => <option key={position.id} value={position.id}>{positionLabel(position)} · {position.position_code}</option>)}</select></td>
                            <td><select aria-label={`${rowLabel} year of movement`} disabled={!canWrite} value={trackingRow.movement_year || ''} onChange={(event) => updateTracking(trackingRow.readiness, 'movement_year', event.target.value || null)}><option value="">Select a year</option>{['2026', '2027', '2028', '2029', '2030'].map((movementYear) => <option key={movementYear} value={movementYear}>{movementYear}</option>)}<option value="2030_ONWARD">2030 onward</option></select></td>
                            <td><textarea aria-label={`${rowLabel} follow up action`} disabled={!canWrite} rows={3} maxLength={5000} value={trackingRow.follow_up_action || ''} onChange={(event) => updateTracking(trackingRow.readiness, 'follow_up_action', nullableText(event.target.value))} /></td>
                            <td><input aria-label={`${rowLabel} responsible`} disabled={!canWrite} maxLength={160} value={trackingRow.responsible || ''} onChange={(event) => updateTracking(trackingRow.readiness, 'responsible', nullableText(event.target.value))} /></td>
                            <td><input aria-label={`${rowLabel} tracking time`} disabled={!canWrite} maxLength={160} value={trackingRow.tracking_time || ''} onChange={(event) => updateTracking(trackingRow.readiness, 'tracking_time', nullableText(event.target.value))} /></td>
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
                  {isPage ? 'Back to people' : 'Close'}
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
