import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useAuth } from '../auth/authState'
import { StatusPanel } from '../components/feedback/StatusPanel'
import {
  exportTalentCardPdfs,
  exportLatestDashboardWorkbook,
  exportMeetingDashboardWorkbook,
  importPositionWorkbook,
} from '../api/dataTransfer'
import {
  createManagedTalent,
  deleteManagedTalent,
  getManagedTalents,
  updateManagedTalent,
  type ManagedTalent,
  type ManagedTalentCreate,
  type ManagedTalentUpdate,
} from '../api/talents'
import { useDebouncedValue } from '../hooks/useDebouncedValue'
import styles from './AdministrationPage.module.css'

const PAGE_SIZE = 20

const READINESS_LABELS = {
  READY_NOW: 'Ready-Now',
  READY_2_3_YEARS: '2–3 years',
  READY_3_PLUS_YEARS: '3 years+',
} as const

interface TalentFormDraft {
  employee_ref: string
  display_name: string
  grade: string
  division: string
  function_name: string
  location: string
  performance: string
  tp_info: string
  tp_year: string
  current_position_since: string
  retirement_countdown: string
  tenure_count: string
  is_unstable: '' | 'true' | 'false'
  key_to_retain: '' | 'true' | 'false'
}

const EMPTY_DRAFT: TalentFormDraft = {
  employee_ref: '',
  display_name: '',
  grade: '',
  division: '',
  function_name: '',
  location: '',
  performance: '',
  tp_info: '',
  tp_year: '',
  current_position_since: '',
  retirement_countdown: '',
  tenure_count: '',
  is_unstable: '',
  key_to_retain: '',
}

function nullableText(value: string): string | null {
  const normalized = value.trim()
  return normalized || null
}

function nullableBoolean(value: TalentFormDraft['is_unstable']): boolean | null {
  return value === '' ? null : value === 'true'
}

function toDraft(talent: ManagedTalent): TalentFormDraft {
  return {
    employee_ref: talent.employee_ref || '',
    display_name: talent.display_name,
    grade: talent.grade || '',
    division: talent.division || '',
    function_name: talent.function_name || '',
    location: talent.location || '',
    performance: talent.performance || '',
    tp_info: talent.tp_info || '',
    tp_year: talent.tp_year === null ? '' : String(talent.tp_year),
    current_position_since: talent.current_position_since || '',
    retirement_countdown: talent.retirement_countdown || '',
    tenure_count: talent.tenure_count || '',
    is_unstable: talent.is_unstable === null ? '' : String(talent.is_unstable) as 'true' | 'false',
    key_to_retain: talent.key_to_retain === null ? '' : String(talent.key_to_retain) as 'true' | 'false',
  }
}

function commonPayload(draft: TalentFormDraft): Omit<ManagedTalentCreate, 'employee_ref'> {
  return {
    display_name: draft.display_name.trim(),
    grade: nullableText(draft.grade),
    division: nullableText(draft.division),
    function_name: nullableText(draft.function_name),
    location: nullableText(draft.location),
    performance: nullableText(draft.performance),
    tp_info: nullableText(draft.tp_info),
    tp_year: draft.tp_year ? Number(draft.tp_year) : null,
    current_position_since: draft.current_position_since || null,
    retirement_countdown: nullableText(draft.retirement_countdown),
    tenure_count: nullableText(draft.tenure_count),
    is_unstable: nullableBoolean(draft.is_unstable),
    key_to_retain: nullableBoolean(draft.key_to_retain),
  }
}

function mutationError(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback
}

export function AdministrationPage() {
  const { isHrAdmin } = useAuth()
  const queryClient = useQueryClient()
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [importFile, setImportFile] = useState<File | null>(null)
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(1)
  const [formOpen, setFormOpen] = useState(false)
  const [editingTalent, setEditingTalent] = useState<ManagedTalent | null>(null)
  const [draft, setDraft] = useState<TalentFormDraft>(EMPTY_DRAFT)
  const [selectedTalentIds, setSelectedTalentIds] = useState<Set<string>>(new Set())
  const debouncedQuery = useDebouncedValue(query, 350)

  useEffect(() => {
    setPage(1)
  }, [debouncedQuery])

  const talentQuery = useQuery({
    queryKey: ['managed-talents', debouncedQuery, page],
    queryFn: ({ signal }) =>
      getManagedTalents(debouncedQuery, page, PAGE_SIZE, signal),
    placeholderData: keepPreviousData,
    enabled: isHrAdmin,
    retry: false,
  })

  async function refreshBusinessData() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['managed-talents'] }),
      queryClient.invalidateQueries({ queryKey: ['positions'] }),
      queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] }),
      queryClient.invalidateQueries({ queryKey: ['talent-review-cards'] }),
    ])
  }

  const importMutation = useMutation({
    mutationFn: importPositionWorkbook,
    onSuccess: async () => {
      setImportFile(null)
      if (fileInputRef.current) {
        fileInputRef.current.value = ''
      }
      await refreshBusinessData()
    },
  })

  const exportMutation = useMutation({
    mutationFn: exportLatestDashboardWorkbook,
    onSuccess: ({ blob, filename }) => {
      const objectUrl = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = objectUrl
      link.download = filename || 'spl-dashboard-export.xlsx'
      document.body.append(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(objectUrl)
    },
  })

  const meetingExportMutation = useMutation({
    mutationFn: exportMeetingDashboardWorkbook,
    onSuccess: ({ blob, filename }) => {
      const objectUrl = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = objectUrl
      link.download = filename || 'meeting-dashboard-export.xlsx'
      document.body.append(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(objectUrl)
    },
  })

  const talentCardExportMutation = useMutation({
    mutationFn: () => exportTalentCardPdfs([...selectedTalentIds]),
    onSuccess: ({ blob, filename }) => {
      const objectUrl = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = objectUrl
      link.download = filename || 'talent-cards-2027.zip'
      document.body.append(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(objectUrl)
    },
  })

  const saveMutation = useMutation({
    mutationFn: () => {
      const payload = commonPayload(draft)
      if (editingTalent) {
        const update: ManagedTalentUpdate = {
          ...payload,
          version: editingTalent.version,
        }
        return updateManagedTalent(editingTalent.id, update)
      }
      return createManagedTalent({
        ...payload,
        employee_ref: draft.employee_ref.trim().toUpperCase(),
      })
    },
    onSuccess: async () => {
      setFormOpen(false)
      setEditingTalent(null)
      setDraft(EMPTY_DRAFT)
      await refreshBusinessData()
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (talent: ManagedTalent) =>
      deleteManagedTalent(talent.id, talent.version),
    onSuccess: refreshBusinessData,
  })

  function updateDraft<Key extends keyof TalentFormDraft>(
    field: Key,
    value: TalentFormDraft[Key],
  ) {
    setDraft((current) => ({ ...current, [field]: value }))
    saveMutation.reset()
  }

  function startCreate() {
    setEditingTalent(null)
    setDraft(EMPTY_DRAFT)
    setFormOpen(true)
    saveMutation.reset()
  }

  function startEdit(talent: ManagedTalent) {
    setEditingTalent(talent)
    setDraft(toDraft(talent))
    setFormOpen(true)
    saveMutation.reset()
  }

  function cancelEdit() {
    setFormOpen(false)
    setEditingTalent(null)
    setDraft(EMPTY_DRAFT)
    saveMutation.reset()
  }

  function confirmDelete(talent: ManagedTalent) {
    if (window.confirm(`Delete “${talent.display_name}”? People linked to positions, nominations, or calibration records cannot be deleted.`)) {
      deleteMutation.mutate(talent)
    }
  }

  function toggleTalentCard(talentId: string, checked: boolean) {
    setSelectedTalentIds((current) => {
      const next = new Set(current)
      if (checked) {
        next.add(talentId)
      } else {
        next.delete(talentId)
      }
      return next
    })
    talentCardExportMutation.reset()
  }

  if (!isHrAdmin) {
    return (
      <StatusPanel tone="error" label="Administration access denied">
        This page is available to HR Admins only.
      </StatusPanel>
    )
  }

  const canSave = Boolean(
    draft.display_name.trim() && (editingTalent || draft.employee_ref.trim()),
  )
  const selectableTalents = talentQuery.data?.items.filter(
    (talent) => talent.talent_card_available,
  ) ?? []
  const allVisibleSelected = selectableTalents.length > 0
    && selectableTalents.every((talent) => selectedTalentIds.has(talent.id))
  const someVisibleSelected = selectableTalents.some((talent) =>
    selectedTalentIds.has(talent.id),
  )

  return (
    <div className={styles.workspace}>
      <header className={styles.pageHeader}>
        <div>
          <p>Data administration</p>
          <h1>Administration</h1>
          <span>Manage position and people master data, and export the latest database results.</span>
        </div>
      </header>

      <section className={styles.transferSection} aria-labelledby="excel-management-heading">
        <div className={styles.sectionHeading}>
          <div>
            <h2 id="excel-management-heading">Excel data management</h2>
            <p>Uploads are validated before commit; conflicts or errors do not modify the database.</p>
          </div>
        </div>
        <div className={styles.transferGrid}>
          <article>
            <h3>Upload position and incumbent data</h3>
            <p>Select a position&amp;incumbent.xlsx file containing stable position_code and employee_ref values.</p>
            <input
              ref={fileInputRef}
              aria-label="Select position and incumbent Excel file"
              type="file"
              accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              disabled={importMutation.isPending}
              onChange={(event) => {
                setImportFile(event.currentTarget.files?.[0] ?? null)
                importMutation.reset()
              }}
            />
            <button
              type="button"
              disabled={!importFile || importMutation.isPending}
              onClick={() => {
                if (importFile) {
                  importMutation.mutate(importFile)
                }
              }}
            >
              {importMutation.isPending ? 'Importing…' : 'Upload and refresh'}
            </button>
            {importMutation.isError && (
              <p className={styles.errorText} role="alert">
                {mutationError(importMutation.error, 'Import failed. Check the file and try again.')}
              </p>
            )}
            {importMutation.isSuccess && (
              <p className={styles.successText} role="status">
                Import complete: {importMutation.data.add_count} added, {importMutation.data.update_count} updated.
              </p>
            )}
          </article>

          <article>
            <h3>Export position and nomination data</h3>
            <p>Download the latest positions, people, and nominations across all three readiness horizons.</p>
            <button
              type="button"
              disabled={exportMutation.isPending}
              onClick={() => exportMutation.mutate()}
            >
              {exportMutation.isPending ? 'Generating…' : 'Export Excel'}
            </button>
            {exportMutation.isError && (
              <p className={styles.errorText} role="alert">
                {mutationError(exportMutation.error, 'Export failed. Try again later.')}
              </p>
            )}
            {exportMutation.isSuccess && (
              <p className={styles.successText} role="status">Excel download started.</p>
            )}
          </article>

          <article>
            <h3>Export meeting Dashboard data</h3>
            <p>Download the latest saved meeting data in Export-Position and Export-Talent sheets.</p>
            <button
              type="button"
              disabled={meetingExportMutation.isPending}
              onClick={() => meetingExportMutation.mutate()}
            >
              {meetingExportMutation.isPending ? 'Generating…' : 'Export meeting Excel'}
            </button>
            {meetingExportMutation.isError && (
              <p className={styles.errorText} role="alert">
                {mutationError(meetingExportMutation.error, 'Meeting data export failed. Try again later.')}
              </p>
            )}
            {meetingExportMutation.isSuccess && (
              <p className={styles.successText} role="status">Meeting Excel download started.</p>
            )}
          </article>
        </div>
      </section>

      <section className={styles.peopleSection} aria-labelledby="people-management-heading">
        <div className={styles.peopleHeading}>
          <div>
            <h2 id="people-management-heading">People management</h2>
            <p>People master data is version-controlled; assessments and annual meeting results remain managed in Talent Card.</p>
          </div>
          <button type="button" onClick={startCreate}>Add person</button>
        </div>

        <div className={styles.peopleTools}>
          <label className={styles.searchField}>
            <span>Search people</span>
            <input
              type="search"
              aria-label="Search people"
              value={query}
              maxLength={160}
              placeholder="Enter a name or internal reference"
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <div className={styles.exportControls}>
            <span>{selectedTalentIds.size} selected</span>
            <button
              type="button"
              disabled={!selectedTalentIds.size || talentCardExportMutation.isPending}
              onClick={() => talentCardExportMutation.mutate()}
            >
              {talentCardExportMutation.isPending ? 'Generating PDFs…' : 'Export Talent Card PDFs'}
            </button>
          </div>
        </div>
        {talentCardExportMutation.isError && (
          <p className={styles.errorText} role="alert">
            {mutationError(talentCardExportMutation.error, 'Talent Card PDFs could not be exported.')}
          </p>
        )}
        {talentCardExportMutation.isSuccess && (
          <p className={styles.successText} role="status">
            Download started. The ZIP contains one PDF for each selected person.
          </p>
        )}

        {formOpen && (
          <form
            className={styles.talentForm}
            aria-label={editingTalent ? 'Edit person' : 'Add person'}
            onSubmit={(event) => {
              event.preventDefault()
              if (canSave && !saveMutation.isPending) {
                saveMutation.mutate()
              }
            }}
          >
            <div className={styles.formHeader}>
              <div>
                <h3>{editingTalent ? 'Edit person' : 'Add person'}</h3>
                <p>{editingTalent ? 'The internal reference remains stable after creation and cannot be changed.' : 'The internal reference is used for import matching and is not exposed in Talent Card URLs.'}</p>
              </div>
              <button type="button" onClick={cancelEdit}>Cancel</button>
            </div>

            <fieldset>
              <legend>Basic information</legend>
              <div className={styles.formGrid}>
                <label><span>Employee reference</span><input aria-label="Internal reference" required disabled={Boolean(editingTalent)} maxLength={100} value={draft.employee_ref} onChange={(event) => updateDraft('employee_ref', event.target.value)} /></label>
                <label><span>Name</span><input aria-label="Name" required maxLength={160} value={draft.display_name} onChange={(event) => updateDraft('display_name', event.target.value)} /></label>
                <label><span>Salary grade</span><input aria-label="Salary grade" maxLength={40} value={draft.grade} onChange={(event) => updateDraft('grade', event.target.value)} /></label>
                <label><span>Division</span><input aria-label="Division" maxLength={50} value={draft.division} onChange={(event) => updateDraft('division', event.target.value)} /></label>
                <label><span>Function</span><input aria-label="Function" maxLength={80} value={draft.function_name} onChange={(event) => updateDraft('function_name', event.target.value)} /></label>
                <label><span>Location</span><input aria-label="Location" maxLength={80} value={draft.location} onChange={(event) => updateDraft('location', event.target.value)} /></label>
              </div>
            </fieldset>

            <fieldset>
              <legend>Talent and tenure information</legend>
              <div className={styles.formGrid}>
                <label><span>Performance</span><input aria-label="Performance" maxLength={20} value={draft.performance} onChange={(event) => updateDraft('performance', event.target.value)} /></label>
                <label><span>TP info</span><input aria-label="TP info" maxLength={50} value={draft.tp_info} onChange={(event) => updateDraft('tp_info', event.target.value)} /></label>
                <label><span>TP year</span><input aria-label="TP year" type="number" min="2000" max="2100" value={draft.tp_year} onChange={(event) => updateDraft('tp_year', event.target.value)} /></label>
                <label><span>Position since</span><input aria-label="Position since" type="date" value={draft.current_position_since} onChange={(event) => updateDraft('current_position_since', event.target.value)} /></label>
                <label><span>Retirement countdown</span><input aria-label="Retirement countdown" maxLength={30} value={draft.retirement_countdown} onChange={(event) => updateDraft('retirement_countdown', event.target.value)} /></label>
                <label><span>Seniority</span><input aria-label="Seniority" maxLength={30} value={draft.tenure_count} onChange={(event) => updateDraft('tenure_count', event.target.value)} /></label>
                <label><span>Stability</span><select aria-label="Stability" value={draft.is_unstable} onChange={(event) => updateDraft('is_unstable', event.target.value as TalentFormDraft['is_unstable'])}><option value="">Not set</option><option value="false">Stable</option><option value="true">Unstable</option></select></label>
                <label><span>Key to retain</span><select aria-label="Key to retain" value={draft.key_to_retain} onChange={(event) => updateDraft('key_to_retain', event.target.value as TalentFormDraft['key_to_retain'])}><option value="">Not set</option><option value="true">Yes</option><option value="false">No</option></select></label>
              </div>
            </fieldset>

            <div className={styles.formActions}>
              {saveMutation.isError && (
                <p className={styles.errorText} role="alert">
                  {mutationError(saveMutation.error, 'Person data could not be saved. Refresh and try again.')}
                </p>
              )}
              <button type="submit" disabled={!canSave || saveMutation.isPending}>
                {saveMutation.isPending ? 'Saving…' : editingTalent ? 'Save changes' : 'Create person'}
              </button>
            </div>
          </form>
        )}

        {talentQuery.isPending ? (
          <div className={styles.state} role="status">Loading people…</div>
        ) : talentQuery.isError ? (
          <div className={styles.state} role="alert">
            <p>Unable to load people.</p>
            <button type="button" onClick={() => void talentQuery.refetch()}>Retry</button>
          </div>
        ) : talentQuery.data && talentQuery.data.items.length > 0 ? (
          <>
            <div className={styles.tableViewport} tabIndex={0} aria-label="People management table">
              <table>
                <caption>People master data managed by HR Admins</caption>
                <thead>
                  <tr>
                    <th scope="col" className={styles.selectionCell}>
                      <input
                        type="checkbox"
                        aria-label="Select all available Talent Cards on this page"
                        checked={allVisibleSelected}
                        disabled={!selectableTalents.length}
                        ref={(element) => {
                          if (element) {
                            element.indeterminate = someVisibleSelected && !allVisibleSelected
                          }
                        }}
                        onChange={(event) => {
                          const checked = event.target.checked
                          setSelectedTalentIds((current) => {
                            const next = new Set(current)
                            selectableTalents.forEach((talent) => {
                              if (checked) next.add(talent.id)
                              else next.delete(talent.id)
                            })
                            return next
                          })
                          talentCardExportMutation.reset()
                        }}
                      />
                    </th>
                    <th scope="col">Employee reference</th>
                    <th scope="col">Name</th>
                    <th scope="col">Division / Function</th>
                    <th scope="col">Location</th>
                    <th scope="col">Position nominations</th>
                    <th scope="col">Status</th>
                    <th scope="col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {talentQuery.data.items.map((talent) => (
                    <tr key={talent.id}>
                      <td className={styles.selectionCell}>
                        <input
                          type="checkbox"
                          aria-label={`Select Talent Card for ${talent.display_name}`}
                          checked={selectedTalentIds.has(talent.id)}
                          disabled={!talent.talent_card_available}
                          title={talent.talent_card_available ? undefined : 'No active position is available for this Talent Card'}
                          onChange={(event) => toggleTalentCard(talent.id, event.target.checked)}
                        />
                      </td>
                      <td className={styles.employeeRef}>{talent.employee_ref || 'Missing'}</td>
                      <td><strong>{talent.display_name}</strong><span>{talent.grade || '—'}</span></td>
                      <td>{[talent.division, talent.function_name].filter(Boolean).join(' / ') || '—'}</td>
                      <td>{talent.location || '—'}</td>
                      <td>
                        {talent.nominations.length > 0
                          ? talent.nominations.map((nomination) => (
                              <span key={`${nomination.position_id}-${nomination.readiness}`}>
                                {nomination.position_code} · {READINESS_LABELS[nomination.readiness]}
                              </span>
                            ))
                          : '—'}
                      </td>
                      <td><span className={talent.is_active ? styles.activeStatus : styles.inactiveStatus}>{talent.is_active ? 'Active' : 'Inactive'}</span></td>
                      <td>
                        <div className={styles.rowActions}>
                          <button type="button" onClick={() => startEdit(talent)}>Edit</button>
                          <button type="button" disabled={deleteMutation.isPending} onClick={() => confirmDelete(talent)}>Delete</button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {deleteMutation.isError && (
              <p className={styles.errorText} role="alert">
                {mutationError(deleteMutation.error, 'Person deletion failed. Confirm that the person has no position, nomination, or calibration associations.')}
              </p>
            )}
            {talentQuery.data.total_pages > 1 && (
              <nav className={styles.pagination} aria-label="People pagination">
                <span>Page {talentQuery.data.page} of {talentQuery.data.total_pages}</span>
                <div>
                  <button type="button" disabled={page <= 1} onClick={() => setPage((current) => current - 1)}>Previous</button>
                  <button type="button" disabled={page >= talentQuery.data.total_pages} onClick={() => setPage((current) => current + 1)}>Next</button>
                </div>
              </nav>
            )}
          </>
        ) : (
          <div className={styles.state}>No matching people found.</div>
        )}
      </section>
    </div>
  )
}
