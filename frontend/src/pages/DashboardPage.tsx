import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, apiRequest } from '../api/client'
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

interface ExcelPreviewResponse {
  preview_token: string
  file_sha256: string
  add_count: number
  update_count: number
  conflict_count: number
  error_count: number
}

interface ExcelCommitResponse {
  status: 'COMMITTED'
  add_count: number
  update_count: number
  row_count: number
}

async function importPositionWorkbook(file: File) {
  const formData = new FormData()
  formData.append('file', file)
  const preview = await apiRequest<ExcelPreviewResponse>('/import/excel/preview', {
    method: 'POST',
    body: formData,
  })
  if (preview.conflict_count || preview.error_count) {
    throw new ApiError(
      409,
      'IMPORT_PREVIEW_HAS_ISSUES',
      '文件存在 ' + preview.conflict_count + ' 个冲突和 ' + preview.error_count + ' 个错误，未写入数据库。',
    )
  }
  return apiRequest<ExcelCommitResponse>('/import/excel/commit', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      preview_token: preview.preview_token,
      file_sha256: preview.file_sha256,
    }),
  })
}
const EMPTY_FILTERS: DashboardFilters = {
  q: '',
  division: '',
  functionName: '',
  location: '',
  vacancyRisk: '',
}

export function DashboardPage() {
  const { canEdit, isHrAdmin } = useAuth()
  const queryClient = useQueryClient()
  const [filters, setFilters] = useState<DashboardFilters>(EMPTY_FILTERS)
  const [page, setPage] = useState(1)
  const [importFile, setImportFile] = useState<File | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const debouncedFilters = useDebouncedValue(filters, 350)
  const importMutation = useMutation({
    mutationFn: importPositionWorkbook,
    onSuccess: async () => {
      setPage(1)
      setImportFile(null)
      if (fileInputRef.current) {
        fileInputRef.current.value = ''
      }
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['positions'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] }),
      ])
    },
  })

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
          <p className={styles.context}>SL2 succession planning</p>
          <h1>Position Dashboard</h1>
          <p className={styles.scope}>当前视图展示有效岗位，并支持维护三个成熟度阶段的提名。</p>
        </div>
        <div className={styles.refreshState} aria-live="polite">
          <span className={isRefreshing ? styles.pulse : styles.steady} aria-hidden="true" />
          {isRefreshing ? '正在更新' : '数据已同步'}
        </div>
      </header>

      {isHrAdmin && (
        <section className={styles.importSection} aria-labelledby="position-import-heading">
          <div>
            <h2 id="position-import-heading">更新岗位与在岗人员数据</h2>
            <p>上传包含稳定 position_code 和 employee_ref 的 position&amp;incumbent.xlsx。</p>
          </div>
          <div className={styles.importControls}>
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
          </div>
          {importMutation.isError && (
            <p className={styles.importError} role="alert">
              {importMutation.error instanceof Error
                ? importMutation.error.message
                : '导入失败，请检查文件后重试。'}
            </p>
          )}
          {importMutation.isSuccess && (
            <p className={styles.importSuccess} role="status">
              导入完成：新增 {importMutation.data.add_count} 项，更新 {importMutation.data.update_count} 项；岗位数据已刷新。
            </p>
          )}
        </section>
      )}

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
            <input
              type="search"
              list="incumbent-filter-options"
              aria-label="搜索岗位或在岗人员"
              value={filters.q}
              maxLength={160}
              autoComplete="off"
              placeholder="输入姓名、岗位编码或岗位名称"
              onChange={(event) => updateFilter('q', event.target.value)}
            />
            <datalist id="incumbent-filter-options">
              {incumbentOptions.map((option) => (
                <option key={option.name} value={option.name} label={option.context} />
              ))}
            </datalist>
          </label>
          <label>
            <span>Division</span>
            <input
              value={filters.division}
              maxLength={50}
              placeholder="例如 DEV"
              onChange={(event) => updateFilter('division', event.target.value)}
            />
          </label>
          <label>
            <span>Function</span>
            <input
              value={filters.functionName}
              maxLength={80}
              placeholder="例如 Engineering"
              onChange={(event) => updateFilter('functionName', event.target.value)}
            />
          </label>
          <label>
            <span>Location</span>
            <input
              value={filters.location}
              maxLength={80}
              placeholder="输入地点"
              onChange={(event) => updateFilter('location', event.target.value)}
            />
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
