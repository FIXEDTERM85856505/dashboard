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
  exportLatestDashboardWorkbook,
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
  READY_NOW: 'Ready-now',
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
    if (window.confirm(`确认删除人员“${talent.display_name}”吗？已关联岗位、提名或校准记录的人员不会被删除。`)) {
      deleteMutation.mutate(talent)
    }
  }

  if (!isHrAdmin) {
    return (
      <StatusPanel tone="error" label="Administration 无访问权限">
        该页面仅供 HR Admin 使用。
      </StatusPanel>
    )
  }

  const canSave = Boolean(
    draft.display_name.trim() && (editingTalent || draft.employee_ref.trim()),
  )

  return (
    <div className={styles.workspace}>
      <header className={styles.pageHeader}>
        <div>
          <p>Data administration</p>
          <h1>Administration</h1>
          <span>管理岗位与人员主数据，并导出数据库中的最新结果。</span>
        </div>
      </header>

      <section className={styles.transferSection} aria-labelledby="excel-management-heading">
        <div className={styles.sectionHeading}>
          <div>
            <h2 id="excel-management-heading">Excel 数据管理</h2>
            <p>上传会先完成预览校验；存在冲突或错误时不会写入数据库。</p>
          </div>
        </div>
        <div className={styles.transferGrid}>
          <article>
            <h3>上传岗位与在岗人员数据</h3>
            <p>选择包含稳定 position_code 和 employee_ref 的 position&amp;incumbent.xlsx。</p>
            <input
              ref={fileInputRef}
              aria-label="选择岗位与在岗人员 Excel 文件"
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
              {importMutation.isPending ? '正在导入…' : '上传并刷新'}
            </button>
            {importMutation.isError && (
              <p className={styles.errorText} role="alert">
                {mutationError(importMutation.error, '导入失败，请检查文件后重试。')}
              </p>
            )}
            {importMutation.isSuccess && (
              <p className={styles.successText} role="status">
                导入完成：新增 {importMutation.data.add_count} 项，更新 {importMutation.data.update_count} 项。
              </p>
            )}
          </article>

          <article>
            <h3>导出岗位与提名数据</h3>
            <p>下载数据库中最新的岗位、人员和三个成熟度阶段提名。</p>
            <button
              type="button"
              disabled={exportMutation.isPending}
              onClick={() => exportMutation.mutate()}
            >
              {exportMutation.isPending ? '正在生成…' : '导出 Excel'}
            </button>
            {exportMutation.isError && (
              <p className={styles.errorText} role="alert">
                {mutationError(exportMutation.error, '导出失败，请稍后重试。')}
              </p>
            )}
            {exportMutation.isSuccess && (
              <p className={styles.successText} role="status">Excel 已开始下载。</p>
            )}
          </article>
        </div>
      </section>

      <section className={styles.peopleSection} aria-labelledby="people-management-heading">
        <div className={styles.peopleHeading}>
          <div>
            <h2 id="people-management-heading">人员信息管理</h2>
            <p>人员主数据采用版本控制；Assessment 和年度会议结果仍在 Talent Card 中维护。</p>
          </div>
          <button type="button" onClick={startCreate}>新增人员</button>
        </div>

        <label className={styles.searchField}>
          <span>搜索人员</span>
          <input
            type="search"
            aria-label="搜索人员"
            value={query}
            maxLength={160}
            placeholder="输入姓名或内部唯一标识"
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>

        {formOpen && (
          <form
            className={styles.talentForm}
            aria-label={editingTalent ? '编辑人员' : '新增人员'}
            onSubmit={(event) => {
              event.preventDefault()
              if (canSave && !saveMutation.isPending) {
                saveMutation.mutate()
              }
            }}
          >
            <div className={styles.formHeader}>
              <div>
                <h3>{editingTalent ? '编辑人员信息' : '新增人员'}</h3>
                <p>{editingTalent ? '内部唯一标识创建后保持稳定，不可修改。' : '内部唯一标识用于导入匹配，不会出现在 Talent Card URL 中。'}</p>
              </div>
              <button type="button" onClick={cancelEdit}>取消</button>
            </div>

            <fieldset>
              <legend>基本信息</legend>
              <div className={styles.formGrid}>
                <label><span>Employee reference</span><input aria-label="内部唯一标识" required disabled={Boolean(editingTalent)} maxLength={100} value={draft.employee_ref} onChange={(event) => updateDraft('employee_ref', event.target.value)} /></label>
                <label><span>Name</span><input aria-label="人员姓名" required maxLength={160} value={draft.display_name} onChange={(event) => updateDraft('display_name', event.target.value)} /></label>
                <label><span>Salary grade</span><input aria-label="职级" maxLength={40} value={draft.grade} onChange={(event) => updateDraft('grade', event.target.value)} /></label>
                <label><span>Division</span><input aria-label="人员部门" maxLength={50} value={draft.division} onChange={(event) => updateDraft('division', event.target.value)} /></label>
                <label><span>Function</span><input aria-label="人员职能" maxLength={80} value={draft.function_name} onChange={(event) => updateDraft('function_name', event.target.value)} /></label>
                <label><span>Location</span><input aria-label="人员地点" maxLength={80} value={draft.location} onChange={(event) => updateDraft('location', event.target.value)} /></label>
              </div>
            </fieldset>

            <fieldset>
              <legend>人才与任职信息</legend>
              <div className={styles.formGrid}>
                <label><span>Performance</span><input aria-label="绩效" maxLength={20} value={draft.performance} onChange={(event) => updateDraft('performance', event.target.value)} /></label>
                <label><span>TP info</span><input aria-label="TP 信息" maxLength={50} value={draft.tp_info} onChange={(event) => updateDraft('tp_info', event.target.value)} /></label>
                <label><span>TP year</span><input aria-label="TP 年度" type="number" min="2000" max="2100" value={draft.tp_year} onChange={(event) => updateDraft('tp_year', event.target.value)} /></label>
                <label><span>Position since</span><input aria-label="任职日期" type="date" value={draft.current_position_since} onChange={(event) => updateDraft('current_position_since', event.target.value)} /></label>
                <label><span>Retirement countdown</span><input aria-label="退休倒计时" maxLength={30} value={draft.retirement_countdown} onChange={(event) => updateDraft('retirement_countdown', event.target.value)} /></label>
                <label><span>Seniority</span><input aria-label="任职年限" maxLength={30} value={draft.tenure_count} onChange={(event) => updateDraft('tenure_count', event.target.value)} /></label>
                <label><span>Stability</span><select aria-label="稳定性" value={draft.is_unstable} onChange={(event) => updateDraft('is_unstable', event.target.value as TalentFormDraft['is_unstable'])}><option value="">未设置</option><option value="false">Stable</option><option value="true">Unstable</option></select></label>
                <label><span>Key to retain</span><select aria-label="保留关键性" value={draft.key_to_retain} onChange={(event) => updateDraft('key_to_retain', event.target.value as TalentFormDraft['key_to_retain'])}><option value="">未设置</option><option value="true">Yes</option><option value="false">No</option></select></label>
              </div>
            </fieldset>

            <div className={styles.formActions}>
              {saveMutation.isError && (
                <p className={styles.errorText} role="alert">
                  {mutationError(saveMutation.error, '人员信息保存失败，请刷新后重试。')}
                </p>
              )}
              <button type="submit" disabled={!canSave || saveMutation.isPending}>
                {saveMutation.isPending ? '保存中…' : editingTalent ? '保存修改' : '创建人员'}
              </button>
            </div>
          </form>
        )}

        {talentQuery.isPending ? (
          <div className={styles.state} role="status">正在加载人员数据…</div>
        ) : talentQuery.isError ? (
          <div className={styles.state} role="alert">
            <p>无法加载人员数据。</p>
            <button type="button" onClick={() => void talentQuery.refetch()}>重新加载</button>
          </div>
        ) : talentQuery.data && talentQuery.data.items.length > 0 ? (
          <>
            <div className={styles.tableViewport} tabIndex={0} aria-label="人员信息表格">
              <table>
                <caption>HR Admin 可维护的人员主数据</caption>
                <thead>
                  <tr>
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
                      <td className={styles.employeeRef}>{talent.employee_ref || '待补充'}</td>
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
                          <button type="button" onClick={() => startEdit(talent)}>编辑</button>
                          <button type="button" disabled={deleteMutation.isPending} onClick={() => confirmDelete(talent)}>删除</button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {deleteMutation.isError && (
              <p className={styles.errorText} role="alert">
                {mutationError(deleteMutation.error, '人员删除失败。请确认该人员没有岗位、提名或校准关联。')}
              </p>
            )}
            {talentQuery.data.total_pages > 1 && (
              <nav className={styles.pagination} aria-label="人员信息分页">
                <span>Page {talentQuery.data.page} of {talentQuery.data.total_pages}</span>
                <div>
                  <button type="button" disabled={page <= 1} onClick={() => setPage((current) => current - 1)}>上一页</button>
                  <button type="button" disabled={page >= talentQuery.data.total_pages} onClick={() => setPage((current) => current + 1)}>下一页</button>
                </div>
              </nav>
            )}
          </>
        ) : (
          <div className={styles.state}>没有匹配的人员数据。</div>
        )}
      </section>
    </div>
  )
}
