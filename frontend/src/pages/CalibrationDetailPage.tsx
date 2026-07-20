import { useMutation, useQuery } from '@tanstack/react-query'
import { useAuth } from '../auth/authState'
import { useCallback, useEffect, useMemo, useRef } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import {
  getCalibrationDetail,
  getTalentCard,
  saveAssessment,
  saveCalibrationDraft,
  submitCalibration,
  type AssessmentData,
  type CalibrationDraftData,
} from '../api/calibration'
import { useAutosaveSection, type AutosaveStatus } from '../hooks/useAutosaveSection'
import styles from './CalibrationDetailPage.module.css'

const EMPTY_ASSESSMENT: AssessmentData = {
  version: 0,
  competency_leadership: null,
  potential_willingness: null,
  mobility_check: null,
  cross_division: null,
  cross_function: null,
  international_experience: null,
  leadership_experience: null,
  project_experience: null,
  movement_notes: null,
}

const EMPTY_DRAFT: CalibrationDraftData = {
  version: 0,
  ready_now_result: null,
  ready_2_3_result: null,
  ready_3_5_result: null,
  development_action: null,
}

function SaveState({ status, onRetry }: { status: AutosaveStatus; onRetry: () => void }) {
  return (
    <span className={status === 'error' ? styles.saveError : styles.saveState} aria-live="polite">
      {status === 'saving' ? 'Saving' : status === 'error' ? 'Save failed' : 'Saved'}
      {status === 'error' && (
        <button type="button" onClick={onRetry}>
          重试
        </button>
      )}
    </span>
  )
}

interface CalibrationDetailPageProps {
  mode?: 'calibration' | 'talent-card'
}

export function CalibrationDetailPage({
  mode = 'calibration',
}: CalibrationDetailPageProps) {
  const { canEdit } = useAuth()
  const isTalentCard = mode === 'talent-card'
  const canWrite = canEdit && !isTalentCard
  const { positionId = '', talentId = '' } = useParams()
  const [searchParams] = useSearchParams()
  const year = Number(searchParams.get('year') || '')
  const validYear = Number.isInteger(year) && year >= 2000 && year <= 2100
  const errorRef = useRef<HTMLDivElement>(null)

  const detailQuery = useQuery({
    queryKey: [
      isTalentCard ? 'talent-card-detail' : 'calibration-detail',
      positionId,
      talentId,
      year,
    ],
    queryFn: ({ signal }) =>
      isTalentCard
        ? getTalentCard(positionId, talentId, year, signal)
        : getCalibrationDetail(positionId, talentId, year, signal),
    enabled: Boolean(positionId && talentId && validYear),
    retry: false,
  })
  const assessmentInitial = useMemo<AssessmentData>(
    () => detailQuery.data?.assessment ?? EMPTY_ASSESSMENT,
    [detailQuery.data?.assessment],
  )
  const draftInitial = useMemo<CalibrationDraftData>(
    () => detailQuery.data?.meeting_result ?? EMPTY_DRAFT,
    [detailQuery.data?.meeting_result],
  )
  const saveAssessmentSection = useCallback(
    async (value: AssessmentData) => {
      const saved = await saveAssessment(talentId, value)
      return {
        version: saved.version,
        competency_leadership: saved.competency_leadership,
        potential_willingness: saved.potential_willingness,
        mobility_check: saved.mobility_check,
        cross_division: saved.cross_division,
        cross_function: saved.cross_function,
        international_experience: saved.international_experience,
        leadership_experience: saved.leadership_experience,
        project_experience: saved.project_experience,
        movement_notes: saved.movement_notes,
      }
    },
    [talentId],
  )
  const saveDraftSection = useCallback(
    async (value: CalibrationDraftData) => {
      const saved = await saveCalibrationDraft(positionId, talentId, year, value)
      return {
        version: saved.version,
        ready_now_result: saved.ready_now_result,
        ready_2_3_result: saved.ready_2_3_result,
        ready_3_5_result: saved.ready_3_5_result,
        development_action: saved.development_action,
      }
    },
    [positionId, talentId, year],
  )
  const assessment = useAutosaveSection(assessmentInitial, saveAssessmentSection)
  const draft = useAutosaveSection(draftInitial, saveDraftSection)
  const submitMutation = useMutation({
    mutationFn: (version: number) =>
      submitCalibration(positionId, talentId, year, version),
    onSuccess: async () => {
      await detailQuery.refetch()
    },
  })
  const hasUnsaved =
    !isTalentCard &&
    (assessment.dirty || draft.dirty || assessment.status === 'saving' || draft.status === 'saving')

  useEffect(() => {
    function warnBeforeLeave(event: BeforeUnloadEvent) {
      if (hasUnsaved) {
        event.preventDefault()
      }
    }
    window.addEventListener('beforeunload', warnBeforeLeave)
    return () => window.removeEventListener('beforeunload', warnBeforeLeave)
  }, [hasUnsaved])

  useEffect(() => {
    if (!validYear || detailQuery.isError) {
      errorRef.current?.focus()
    }
  }, [detailQuery.isError, validYear])

  if (!validYear) {
    return (
      <div ref={errorRef} className={styles.errorSummary} role="alert" tabIndex={-1}>
        <h1>校准年度无效</h1>
        <p>年度必须介于 2000 与 2100 之间。</p>
        <Link to="/">返回 Dashboard</Link>
      </div>
    )
  }

  if (detailQuery.isPending) {
    return (
      <div className={styles.loading} role="status">
        {isTalentCard ? '正在加载人才卡片…' : '正在加载校准上下文…'}
      </div>
    )
  }

  if (detailQuery.isError || !detailQuery.data) {
    return (
      <div ref={errorRef} className={styles.errorSummary} role="alert" tabIndex={-1}>
        <h1>{isTalentCard ? '无法加载人才卡片' : '无法加载校准详情'}</h1>
        <p>
          {isTalentCard
            ? '岗位与在岗人员关联不存在，或服务暂时不可用。'
            : '岗位、人才或提名上下文不存在，或服务暂时不可用。'}
        </p>
        <button type="button" onClick={() => void detailQuery.refetch()}>重新加载</button>
        <Link to="/">返回 Dashboard</Link>
      </div>
    )
  }

  const { position, talent, nominations, checks, meeting_result: result } = detailQuery.data
  const updateAssessmentText = (field: keyof AssessmentData, value: string) =>
    assessment.setValue((current) => ({ ...current, [field]: value }))
  const updateDraftText = (field: keyof CalibrationDraftData, value: string) =>
    draft.setValue((current) => ({ ...current, [field]: value }))
  const confirmCareerElementChange = (
    field: keyof AssessmentData,
    label: string,
    checked: boolean,
  ) => {
    const action = checked ? '勾选' : '取消勾选'
    if (!window.confirm(`确认${action}“${label}”吗？该人员评估为共享信息；确认后会自动保存，并影响其在其他岗位中的 Talent Review。`)) {
      return
    }
    assessment.setValue((current) => ({ ...current, [field]: checked }))
  }

  return (
    <div className={styles.workspace}>
      <header className={styles.header}>
        <div>
          <h1>Talent Review</h1>
          <span>
            {talent.display_name} · {isTalentCard ? 'Incumbent for' : 'Ready for'} {position.position_code} · {position.position_name || '未命名岗位'} · {year}
          </span>
        </div>
        {!isTalentCard && (
          <div className={styles.headerActions}>
            <Link to="/">返回 Dashboard</Link>
            <button
              type="button"
              disabled={!canEdit || result.meeting_status === 'SUBMITTED'}
              onClick={() => { void assessment.flush(); void draft.flush() }}
            >
              Save Draft
            </button>
            <button
              type="button"
              disabled={
                result.meeting_status === 'SUBMITTED' ||
                !canEdit ||
                !result.id ||
                draft.dirty ||
                draft.status !== 'saved' ||
                submitMutation.isPending
              }
              onClick={() => submitMutation.mutate(draft.value.version)}
            >
              {result.meeting_status === 'SUBMITTED' ? 'Submitted' : 'Submit'}
            </button>
          </div>
        )}
      </header>

      <div className={styles.contextGrid}>
        <section className={styles.personSection} aria-labelledby="person-heading">
          <h2 id="person-heading">人员信息</h2>
          <div className={styles.avatar} aria-hidden="true">{talent.display_name.slice(0, 1)}</div>
          <h3>{talent.display_name}</h3>
          <dl>
            <div><dt>Org unit</dt><dd>{talent.division || '—'}</dd></div>
            <div><dt>Salary grade</dt><dd>{talent.grade || '—'}</dd></div>
            <div><dt>Function</dt><dd>{talent.function_name || '—'}</dd></div>
            <div><dt>Location</dt><dd>{talent.location || '—'}</dd></div>
            <div><dt>Position since</dt><dd>{talent.current_position_since || '—'}</dd></div>
            <div><dt>Seniority</dt><dd>{talent.tenure_count || '—'}</dd></div>
          </dl>
          <div className={styles.nominationMeta}>
            {nominations.length > 0
              ? nominations.map((item) => (
                  <span key={item.id}>{item.readiness.replaceAll('_', ' ')}</span>
                ))
              : isTalentCard && <span>INCUMBENT</span>}
          </div>
        </section>

        <form
          className={styles.assessmentSection}
          aria-labelledby="assessment-heading"
          onBlur={isTalentCard ? undefined : () => void assessment.flush()}
        >
          <div className={styles.sectionHeading}>
            <div><h2 id="assessment-heading">人员评估</h2><p>{isTalentCard ? '共享人才评估信息。' : '共享评估；保存后会影响该人才的其他岗位视图。'}</p></div>
            {!isTalentCard && <SaveState status={assessment.status} onRetry={() => void assessment.flush()} />}
          </div>
          {([
            ['competency_leadership', 'Competency & Leadership'],
            ['potential_willingness', 'Potential & Willingness'],
            ['mobility_check', 'Mobility Check'],
            ['movement_notes', 'Movement Notes'],
          ] as const).map(([field, label]) => (
            <label key={field}><span>{label}</span><textarea disabled={!canWrite} rows={3} maxLength={5000} value={assessment.value[field] || ''} onChange={(event) => updateAssessmentText(field, event.target.value)} /></label>
          ))}
          <fieldset className={styles.careerFields}>
            <legend>Career Elements</legend>
            {([
              ['cross_division', 'Cross-Division'], ['cross_function', 'Cross-Function'],
              ['international_experience', 'International'], ['leadership_experience', 'Leadership'],
              ['project_experience', 'Project'],
            ] as const).map(([field, label]) => (
              <label key={field}>
                <input
                  aria-label={label}
                  type="checkbox"
                  disabled={!canWrite}
                  checked={assessment.value[field] === true}
                  onChange={(event) =>
                    confirmCareerElementChange(field, label, event.target.checked)
                  }
                />
                {label}
              </label>
            ))}
          </fieldset>
        </form>

        <aside className={styles.checkSection} aria-labelledby="checks-heading">
          <h2 id="checks-heading">检查项</h2>
          <dl>{checks.map((check) => <div key={check.code} title={check.message}><dt>{check.label}</dt><dd data-status={check.status}>{check.status}</dd></div>)}</dl>
          <div className={styles.sensitiveContext}>
            <span>Performance: {talent.performance || '—'}</span>
            <span>Retirement: {talent.retirement_countdown || '—'}</span>
            <span>TP: {talent.tp_info || '—'} {talent.tp_year || ''}</span>
          </div>
        </aside>
      </div>

      <form
        className={styles.resultSection}
        aria-labelledby="result-heading"
        onBlur={isTalentCard ? undefined : () => void draft.flush()}
      >
        <div className={styles.sectionHeading}>
          <div><h2 id="result-heading">Calibration Meeting Result</h2><p>{result.meeting_status} · {year} · 仅当前岗位上下文</p></div>
          {!isTalentCard && <SaveState status={draft.status} onRetry={() => void draft.flush()} />}
        </div>
        <div className={styles.resultGrid}>
          {([
            ['ready_now_result', 'Ready-now for position'],
            ['ready_2_3_result', '2–3 years ready for position'],
            ['ready_3_5_result', '3–5 years ready for position'],
            ['development_action', 'Development Action · position / capability / timeline / owner'],
          ] as const).map(([field, label]) => (
            <label key={field}><span>{label}</span><textarea disabled={!canWrite || result.meeting_status === 'SUBMITTED'} rows={4} maxLength={5000} value={draft.value[field] || ''} onChange={(event) => updateDraftText(field, event.target.value)} /></label>
          ))}
        </div>
        {!isTalentCard && submitMutation.isError && <p className={styles.saveError} role="alert">提交失败，请刷新后重试。</p>}
      </form>
    </div>
  )
}
