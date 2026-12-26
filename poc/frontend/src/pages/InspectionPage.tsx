// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useMemo, useState, type Dispatch, type ReactNode, type SetStateAction } from 'react'
import { Link } from '@tanstack/react-router'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  ArrowRight01Icon, CheckListIcon, CheckmarkCircle02Icon, CopyIcon, Delete02Icon,
  Download01Icon, FileTextIcon, Loading03Icon, Notification01Icon, PlayIcon, PlusIcon,
  SentIcon, TaskDaily01Icon, WorkHistoryIcon,
} from '@hugeicons/core-free-icons'
import { toast } from 'sonner'
import { useTable, type ColumnDef, type PaginationState } from '@tanstack/react-table'

import {
  api,
  type ApiError,
  type InspectionChannel,
  type InspectionCheck,
  type InspectionCheckType,
  type InspectionComparator,
  type InspectionConfig,
  type InspectionReport,
  type InspectionReportRow,
  type InspectionSection,
  type InspectionSeverity,
  type InspectionTask,
  type InspectionTemplate,
} from '@/lib/api'
import { fetchNotifyTargets, type NotifyTargetSummary } from '@/lib/api/inspection'
import { confirmDialog } from '@/lib/confirm'
import {
  cronValid, isDirty, isTaskSaved, newId, newTask, notifyOptions, reportFilename, toggleIn,
  validateCheck, type CheckDraftError,
} from '@/lib/inspection'
import { useT, type Translate, uiLocale } from '@/lib/i18n'
import { severityLabel } from '@/lib/severity'
import { cn } from '@/lib/utils'
import { inspectionCopy, type InspectionKey } from '@/locales/inspection'
import { useCan } from '@/lib/auth'
import { GatedButton, GateNotice } from '@/components/gated-button'
import { HintTip } from '@/components/hint-tip'
import { IndexCombobox } from '@/components/IndexCombobox'
import { Markdown } from '@/components/markdown'
import { SeverityBadge } from '@/components/severity-badge'
import { EntityList, type EntityRow } from '@/components/shared/entity-list'
import { SettingField } from '@/components/shared/setting-field'
import { AdvancedSection } from '@/components/shared/advanced-section'
import { BlockError, BlockLoading } from '@/components/shared/block-states'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Badge } from '@/components/reui/badge'
import { DataGrid, dataGridFeatures, type DataGridFeatures } from '@/components/reui/data-grid/data-grid'
import { DataGridColumnHeader } from '@/components/reui/data-grid/data-grid-column-header'
import { DataGridPagination } from '@/components/reui/data-grid/data-grid-pagination'
import { DataGridScrollArea } from '@/components/reui/data-grid/data-grid-scroll-area'
import { DataGridTable } from '@/components/reui/data-grid/data-grid-table'
import {
  Frame, FrameDescription, FrameFooter, FrameHeader, FramePanel, FrameTitle,
} from '@/components/reui/frame'
import { IconTile } from '@/components/reui/icon-tile'
import { EnterpriseNotice } from '@/components/license/enterprise-notice'
import { PageHeader } from '@/components/shell/page-header'
import { useEntitlements } from '@/lib/entitlements'
import { Button, buttonVariants } from '@/components/ui/button'
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Separator } from '@/components/ui/separator'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'

/*
 * 巡检 —— 按 cron 定时巡检主机组，超阈值生成 Markdown 报告并推送；也可随时手动跑。
 *
 * 一份 `/api/inspection/config` 文档拆成五个页签：任务 / 检查项 / 报告模板 /
 * 通知渠道 / 报告历史。前四个都编辑同一份本地 `draft`，底部浮条「保存并生效」才
 * 提交（后端保存后重载调度器）。版式按设置页那套：每张卡是一列 `SettingField`
 * 行，表格走 reui data-grid，卡片外壳是 Frame。
 *
 * 通知：任务的 `channels` 里既可以是巡检自带的飞书 webhook，也可以是「通知」页的
 * 任意目标 id（backend/inspection/notify.py）。这里把两者合成一组可选项，目标
 * 本身在通知页管理。
 *
 * 权限：改配置是 config.manage（管理员），立即运行是 job.run（分析员也行）。
 * 没有权限的人看得到全部配置和报告，控件禁用、按钮说明原因。
 *
 * 密钥：webhook 的 secret 从不明文往返。GET 回来是掩码（"ab***"），原样回传时
 * 后端按「以 *** 结尾 ⇒ 沿用原值」处理。
 */

type Tab = 'tasks' | 'checks' | 'templates' | 'channels' | 'history'
type SetDraft = Dispatch<SetStateAction<InspectionConfig | null>>

const COMPARATORS: InspectionComparator[] = ['gt', 'ge', 'lt', 'le', 'eq', 'ne']
const COMPARATOR_SIGN: Record<InspectionComparator, string> = {
  gt: '>', ge: '≥', lt: '<', le: '≤', eq: '=', ne: '≠',
}
const SEVERITIES: InspectionSeverity[] = ['critical', 'high', 'medium', 'low']
const SECTIONS: InspectionSection[] = ['overview', 'trend', 'findings', 'problems', 'suggestion']
const SECTION_KEY: Record<InspectionSection, InspectionKey> = {
  overview: 'secOverview',
  trend: 'secTrend',
  findings: 'secFindings',
  problems: 'secProblems',
  suggestion: 'secSuggestion',
}
const CHECK_TYPES: InspectionCheckType[] = ['metric_threshold', 'host_availability', 'problem_summary']
const CHECK_TYPE_KEY: Record<InspectionCheckType, InspectionKey> = {
  metric_threshold: 'typeMetric',
  host_availability: 'typeHost',
  problem_summary: 'typeProblem',
}
/* 时区：没有通用 combobox，输入框挂一份 IANA 时区 datalist 做补全，占位用浏览器所在时区。
   留空仍是 UTC（后端语义不变），所以 timezoneHint 保留。 */
const BROWSER_TZ = Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Shanghai'
const TIME_ZONES: string[] = (() => {
  try {
    return Intl.supportedValuesOf('timeZone')
  } catch {
    return [BROWSER_TZ]
  }
})()

/* 加检查项对话框里类型下拉每项下面那一行说明（以前是检查项卡片标题旁一大段）。 */
const CHECK_TYPE_DESC_KEY: Record<InspectionCheckType, InspectionKey> = {
  metric_threshold: 'typeMetricDesc',
  host_availability: 'typeHostDesc',
  problem_summary: 'typeProblemDesc',
}
const CHECK_ERROR_KEY: Record<CheckDraftError, InspectionKey> = {
  idRequired: 'errIdRequired',
  idExists: 'errIdExists',
  itemKeyRequired: 'errItemKeyRequired',
  thresholdNaN: 'errThresholdNaN',
}

function errMsg(e: unknown): string {
  return (e as ApiError)?.message || String(e)
}

export function InspectionPage() {
  const t = useT(inspectionCopy)
  const canWrite = useCan('config.manage')
  const [saved, setSaved] = useState<InspectionConfig | null>(null)
  const [draft, setDraft] = useState<InspectionConfig | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [tab, setTab] = useState<Tab>('tasks')

  const [targets, setTargets] = useState<NotifyTargetSummary[] | null>(null)
  const [targetsError, setTargetsError] = useState<string | null>(null)

  const [runningTaskId, setRunningTaskId] = useState<string | null>(null)
  const [report, setReport] = useState<InspectionReport | null>(null)
  const [historyKey, setHistoryKey] = useState(0)

  const load = useCallback(() => {
    setLoadError(null)
    api
      .getInspectionConfig()
      .then((c) => {
        setSaved(c)
        setDraft(c)
      })
      .catch((e: unknown) => setLoadError(errMsg(e)))
    fetchNotifyTargets()
      .then((r) => { setTargets(r.targets ?? []); setTargetsError(null) })
      .catch((e: unknown) => { setTargets([]); setTargetsError(errMsg(e)) })
  }, [])

  useEffect(() => { load() }, [load])

  const dirty = isDirty(draft, saved)

  async function handleSave() {
    if (!draft) return
    setSaving(true)
    try {
      const next = await api.saveInspectionConfig(draft)
      setSaved(next)
      setDraft(next)
      toast.success(t('saved'))
    } catch (e) {
      toast.error(`${t('saveFailed')}: ${errMsg(e)}`)
    } finally {
      setSaving(false)
    }
  }

  async function handleRun(task: InspectionTask) {
    setRunningTaskId(task.id)
    try {
      const rep = await api.runInspection(task.id)
      setReport(rep)
      setHistoryKey((k) => k + 1)
    } catch (e) {
      toast.error(t('runFailed', { msg: `${task.name || task.id} — ${errMsg(e)}` }))
    } finally {
      setRunningTaskId(null)
    }
  }

  async function openReport(id: string) {
    try {
      setReport(await api.getInspectionReport(id))
    } catch (e) {
      toast.error(t('openReportFailed', { msg: errMsg(e) }))
    }
  }

  return (
    <div className="@container flex w-full flex-col gap-5 pb-24">
      <PageHeader title={t('title')} />
      <GateNotice gate="config.manage" />

      {loadError && (
        <Alert variant="destructive">
          <AlertDescription>
            <p>{t('loadFailed')}: {loadError}</p>
            <Button variant="outline" size="sm" className="mt-2 w-fit" onClick={load}>{t('retry')}</Button>
          </AlertDescription>
        </Alert>
      )}

      {!loadError && !draft && <BlockLoading />}

      {draft && (
        <Tabs value={tab} onValueChange={(v) => setTab(v as Tab)} className="w-full flex-col gap-5">
          <TabsList className="max-w-full overflow-x-auto">
            <TabsTrigger value="tasks">
              <HugeiconsIcon icon={TaskDaily01Icon} strokeWidth={2} className="size-3.5" />
              {t('tabTasks')}
            </TabsTrigger>
            <TabsTrigger value="checks">
              <HugeiconsIcon icon={CheckListIcon} strokeWidth={2} className="size-3.5" />
              {t('tabChecks')}
            </TabsTrigger>
            <TabsTrigger value="templates">
              <HugeiconsIcon icon={FileTextIcon} strokeWidth={2} className="size-3.5" />
              {t('tabTemplates')}
            </TabsTrigger>
            <TabsTrigger value="channels">
              <HugeiconsIcon icon={Notification01Icon} strokeWidth={2} className="size-3.5" />
              {t('tabChannels')}
            </TabsTrigger>
            <TabsTrigger value="history">
              <HugeiconsIcon icon={WorkHistoryIcon} strokeWidth={2} className="size-3.5" />
              {t('tabHistory')}
            </TabsTrigger>
          </TabsList>

          <TabsContent value="tasks" className="w-full min-w-0">
            <TasksTab
              draft={draft}
              setDraft={setDraft}
              saved={saved}
              targets={targets ?? []}
              canWrite={canWrite}
              runningTaskId={runningTaskId}
              onRun={(task) => void handleRun(task)}
            />
          </TabsContent>
          <TabsContent value="checks" className="w-full min-w-0">
            <ChecksTab draft={draft} setDraft={setDraft} canWrite={canWrite} />
          </TabsContent>
          <TabsContent value="templates" className="w-full min-w-0">
            <TemplatesTab draft={draft} setDraft={setDraft} canWrite={canWrite} />
          </TabsContent>
          <TabsContent value="channels" className="w-full min-w-0">
            <ChannelsTab
              draft={draft}
              setDraft={setDraft}
              canWrite={canWrite}
              targets={targets}
              targetsError={targetsError}
            />
          </TabsContent>
          <TabsContent value="history" className="w-full min-w-0">
            <HistoryTab refreshKey={historyKey} onOpen={(id) => void openReport(id)} />
          </TabsContent>
        </Tabs>
      )}

      <SaveBar
        dirty={dirty}
        saving={saving}
        onSave={() => void handleSave()}
        onRevert={() => setDraft(saved)}
      />

      <ReportDialog report={report} onClose={() => setReport(null)} />
    </div>
  )
}

/* ---------------- Shared shells ---------------- */

/* 一张卡 = 一组设置行。`FieldGroup` 是 `SettingField` 的响应式断点容器。 */
function SettingsCard({
  title, hint, actions, children, footer,
}: {
  title: ReactNode
  hint?: string
  actions?: ReactNode
  children: ReactNode
  footer?: ReactNode
}) {
  return (
    <Frame dense className="w-full min-w-0">
      <FrameHeader className="flex-row flex-wrap items-center justify-between gap-2">
        <FrameTitle className="flex min-w-0 items-center gap-1.5 text-balance">
          {title}
          {hint ? <HintTip text={hint} /> : null}
        </FrameTitle>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </FrameHeader>
      <FramePanel className="p-0!">
        <FieldGroup className="gap-0">{children}</FieldGroup>
      </FramePanel>
      {footer && <FrameFooter className="gap-2.5">{footer}</FrameFooter>}
    </Frame>
  )
}

/* 「有未保存的修改」浮条。整宽容器里居中，窄屏不会被挤成一个圆。 */
function SaveBar({
  dirty, saving, onSave, onRevert,
}: {
  dirty: boolean
  saving: boolean
  onSave: () => void
  onRevert: () => void
}) {
  const t = useT(inspectionCopy)
  if (!dirty) return null
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-6 z-30 flex justify-center px-3">
      <div
        role="status"
        className="pointer-events-auto flex items-center gap-3 rounded-full border border-border bg-popover px-3 py-2 shadow-lg"
      >
        <span className="block size-1.5 rounded-full bg-primary" aria-hidden="true" />
        <span className="text-sm font-medium">{t('unsaved')}</span>
        <Button variant="ghost" size="sm" onClick={onRevert} disabled={saving}>
          {t('discard')}
        </Button>
        <GatedButton gate="config.manage" className="rounded-full" size="sm" onClick={onSave} disabled={saving}>
          <HugeiconsIcon
            icon={saving ? Loading03Icon : CheckmarkCircle02Icon}
            strokeWidth={2}
            className={cn('size-3.5', saving && 'animate-spin')}
          />
          {saving ? t('saving') : t('saveApply')}
        </GatedButton>
      </div>
    </div>
  )
}

function SeveritySelect({
  value, onChange, disabled, id, label,
}: {
  value: InspectionSeverity
  onChange: (v: InspectionSeverity) => void
  disabled?: boolean
  id?: string
  label: string
}) {
  return (
    <Select value={value} onValueChange={(v) => v && onChange(v as InspectionSeverity)} disabled={disabled}>
      <SelectTrigger id={id} className="w-full" aria-label={label}>
        <SelectValue>{(v) => severityLabel(String(v))}</SelectValue>
      </SelectTrigger>
      <SelectContent>
        {SEVERITIES.map((s) => (
          <SelectItem key={s} value={s}>{severityLabel(s)}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

function ComparatorSelect({
  value, onChange, disabled, id, label,
}: {
  value: InspectionComparator
  onChange: (v: InspectionComparator) => void
  disabled?: boolean
  id?: string
  label: string
}) {
  return (
    <Select value={value} onValueChange={(v) => v && onChange(v as InspectionComparator)} disabled={disabled}>
      <SelectTrigger id={id} className="w-full" aria-label={label}>
        <SelectValue>{(v) => COMPARATOR_SIGN[v as InspectionComparator] ?? String(v)}</SelectValue>
      </SelectTrigger>
      <SelectContent>
        {COMPARATORS.map((op) => (
          <SelectItem key={op} value={op} className="font-mono">{COMPARATOR_SIGN[op]} ({op})</SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

/* ---------------- 1. Tasks ---------------- */

function TasksTab({
  draft, setDraft, saved, targets, canWrite, runningTaskId, onRun,
}: {
  draft: InspectionConfig
  setDraft: SetDraft
  saved: InspectionConfig | null
  targets: NotifyTargetSummary[]
  canWrite: boolean
  runningTaskId: string | null
  onRun: (task: InspectionTask) => void
}) {
  const t = useT(inspectionCopy)
  const canSchedule = useEntitlements().can('scheduled_reports')

  function addTask() {
    const task = newTask(draft.templates[0]?.id ?? 'default')
    setDraft((d) => (d ? { ...d, tasks: [...d.tasks, task] } : d))
  }

  return (
    <div className="flex flex-col gap-5">
      {!canSchedule && <EnterpriseNotice feature="scheduled_reports">{t('scheduleLocked')}</EnterpriseNotice>}
      <SettingsCard title={t('scheduleCard')}>
        <SettingField title={t('timezone')} hint={t('timezoneHint')} labelFor="insp-tz" last>
          <Input
            id="insp-tz"
            value={draft.timezone}
            onChange={(e) => setDraft((d) => (d ? { ...d, timezone: e.target.value } : d))}
            placeholder={BROWSER_TZ}
            disabled={!canWrite}
            className="font-mono text-xs"
            list="insp-tz-options"
          />
          <datalist id="insp-tz-options">
            {TIME_ZONES.map((z) => <option key={z} value={z} />)}
          </datalist>
        </SettingField>
      </SettingsCard>

      {draft.tasks.length === 0 ? (
        <Empty className="border border-dashed">
          <EmptyHeader>
            <EmptyMedia variant="icon">
              <HugeiconsIcon icon={TaskDaily01Icon} strokeWidth={2} />
            </EmptyMedia>
            <EmptyTitle>{t('noTasksTitle')}</EmptyTitle>
            <EmptyDescription>{t('noTasksDesc')}</EmptyDescription>
          </EmptyHeader>
          <GatedButton gate="config.manage" onClick={addTask}>
            <HugeiconsIcon icon={PlusIcon} strokeWidth={2} className="size-3.5" />
            {t('addTask')}
          </GatedButton>
        </Empty>
      ) : (
        <>
          {draft.tasks.map((task) => (
            <TaskCard
              key={task.id}
              task={task}
              draft={draft}
              setDraft={setDraft}
              saved={isTaskSaved(saved, task.id)}
              targets={targets}
              canWrite={canWrite}
              running={runningTaskId === task.id}
              busy={runningTaskId !== null}
              onRun={() => onRun(task)}
            />
          ))}
          <GatedButton gate="config.manage" variant="outline" className="w-fit" onClick={addTask}>
            <HugeiconsIcon icon={PlusIcon} strokeWidth={2} className="size-3.5" />
            {t('addTask')}
          </GatedButton>
        </>
      )}
    </div>
  )
}

function TaskCard({
  task, draft, setDraft, saved, targets, canWrite, running, busy, onRun,
}: {
  task: InspectionTask
  draft: InspectionConfig
  setDraft: SetDraft
  saved: boolean
  targets: NotifyTargetSummary[]
  canWrite: boolean
  running: boolean
  busy: boolean
  onRun: () => void
}) {
  const t = useT(inspectionCopy)
  const idp = `task-${task.id}`
  const options = useMemo(
    () => notifyOptions(targets, draft.channels, task.channels),
    [targets, draft.channels, task.channels],
  )

  function patch(partial: Partial<InspectionTask>) {
    setDraft((d) => (d ? { ...d, tasks: d.tasks.map((x) => (x.id === task.id ? { ...x, ...partial } : x)) } : d))
  }

  async function remove() {
    const ok = await confirmDialog({
      message: t('confirmDeleteTask', { name: task.name || task.id }),
      danger: true,
    })
    if (ok) setDraft((d) => (d ? { ...d, tasks: d.tasks.filter((x) => x.id !== task.id) } : d))
  }

  const cronOk = cronValid(task.cron)

  return (
    <SettingsCard
      title={
        <span className="flex min-w-0 items-center gap-2">
          <span className="truncate">{task.name || t('untitledTask')}</span>
          <Badge size="sm" variant={task.enabled ? 'success-light' : 'secondary'}>
            {task.enabled ? t('enabled') : t('disabled')}
          </Badge>
        </span>
      }
      actions={
        <>
          {/* 页面的主操作是底部保存条；这里是次要动作，用描边。没保存的新任务说一句为什么点不了。 */}
          {!saved && (
            <span id={`${idp}-run-hint`} className="text-xs text-muted-foreground">
              {t('runNeedsSave')}
            </span>
          )}
          <GatedButton
            gate="job.run"
            variant="outline"
            size="sm"
            data-testid="inspection-run-now"
            onClick={onRun}
            disabled={!saved || busy}
            aria-describedby={saved ? undefined : `${idp}-run-hint`}
          >
            <HugeiconsIcon
              icon={running ? Loading03Icon : PlayIcon}
              strokeWidth={2}
              className={cn('size-3.5', running && 'animate-spin')}
            />
            {running ? t('running') : t('runNow')}
          </GatedButton>
          <GatedButton
            gate="config.manage"
            variant="ghost"
            size="icon-sm"
            title={t('deleteTask')}
            aria-label={t('deleteTask')}
            className="text-muted-foreground hover:text-destructive"
            onClick={() => void remove()}
          >
            <HugeiconsIcon icon={Delete02Icon} strokeWidth={2} className="size-3.5" />
          </GatedButton>
        </>
      }
    >
      <SettingField title={t('taskName')} labelFor={`${idp}-name`}>
        <Input
          id={`${idp}-name`}
          value={task.name}
          onChange={(e) => patch({ name: e.target.value })}
          placeholder={t('taskNamePlaceholder')}
          disabled={!canWrite}
        />
      </SettingField>
      <SettingField title={t('taskEnabled')} labelFor={`${idp}-enabled`}>
        <Switch
          id={`${idp}-enabled`}
          checked={task.enabled}
          onCheckedChange={(v) => patch({ enabled: v })}
          disabled={!canWrite}
        />
      </SettingField>
      <SettingField title={t('cron')} hint={t('cronHint')} labelFor={`${idp}-cron`}>
        <Input
          id={`${idp}-cron`}
          value={task.cron}
          onChange={(e) => patch({ cron: e.target.value })}
          placeholder="0 8 * * *"
          disabled={!canWrite}
          aria-invalid={!cronOk || undefined}
          className="font-mono text-xs"
        />
        {!cronOk && <FieldError>{t('cronInvalid')}</FieldError>}
      </SettingField>
      <SettingField title={t('hostGroup')} titleId={`${idp}-hg-title`}>
        {/* IndexCombobox 的 aria-label 是占位文字；外面包一层 group 把行标题挂上。 */}
        <div role="group" aria-labelledby={`${idp}-hg-title`}>
          <IndexCombobox
            value={task.host_group}
            onChange={(v) => patch({ host_group: v })}
            placeholder={t('allHostGroups')}
            disabled={!canWrite}
          />
        </div>
      </SettingField>
      <SettingField title={t('template')} labelFor={`${idp}-tpl`}>
        <Select
          value={task.template}
          onValueChange={(v) => v && patch({ template: String(v) })}
          disabled={!canWrite}
        >
          <SelectTrigger id={`${idp}-tpl`} className="w-full">
            <SelectValue>
              {(v) => draft.templates.find((x) => x.id === v)?.title ?? String(v ?? '')}
            </SelectValue>
          </SelectTrigger>
          <SelectContent>
            {draft.templates.map((tpl) => (
              <SelectItem key={tpl.id} value={tpl.id}>{tpl.title}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </SettingField>
      <SettingField title={t('checks')} titleId={`${idp}-checks-title`} contentClassName="@md/field-group:w-auto @md/field-group:flex-1">
        <ChipToggles
          labelledBy={`${idp}-checks-title`}
          options={draft.checks.map((c) => ({ id: c.id, label: c.id, muted: !c.enabled }))}
          selected={task.checks}
          onToggle={(id) => patch({ checks: toggleIn(task.checks, id) })}
          disabled={!canWrite}
        />
      </SettingField>
      <SettingField
        title={t('notifyTo')}
        titleId={`${idp}-notify-title`}
        hint={t('notifyToHint')}
        contentClassName="@md/field-group:w-auto @md/field-group:flex-1"
        last
      >
        <ChipToggles
          labelledBy={`${idp}-notify-title`}
          options={options.map((o) => ({
            id: o.id,
            label: o.channel ? `${o.label} · ${o.channel}` : `${o.label} · ${t('notifyMissing')}`,
            muted: !o.enabled,
          }))}
          selected={task.channels}
          onToggle={(id) => patch({ channels: toggleIn(task.channels, id) })}
          disabled={!canWrite}
        />
      </SettingField>
    </SettingsCard>
  )
}

/* 多选药丸。ToggleGroup 自带键盘漫游和 aria-pressed。 */
function ChipToggles({
  labelledBy, options, selected, onToggle, disabled,
}: {
  /** 行标题的 id（SettingField titleId）。 */
  labelledBy: string
  options: { id: string; label: string; muted?: boolean }[]
  selected: string[]
  onToggle: (id: string) => void
  disabled?: boolean
}) {
  const t = useT(inspectionCopy)
  if (options.length === 0) {
    return <span className="text-xs text-muted-foreground">{t('noneAvailable')}</span>
  }
  return (
    <ToggleGroup
      multiple
      value={selected}
      onValueChange={(next: string[]) => {
        // 只认这一次点击带来的差异，交给调用方用 toggleIn 改 draft。
        const added = next.find((x) => !selected.includes(x))
        const removed = selected.find((x) => !next.includes(x))
        const id = added ?? removed
        if (id) onToggle(id)
      }}
      variant="outline"
      size="sm"
      aria-labelledby={labelledBy}
      disabled={disabled}
      className="flex-wrap justify-start"
    >
      {options.map((o) => (
        <ToggleGroupItem
          key={o.id}
          value={o.id}
          className={cn('font-mono text-xs', o.muted && 'text-muted-foreground line-through')}
        >
          {o.label}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  )
}

/* ---------------- 2. Checks ---------------- */

function ChecksTab({
  draft, setDraft, canWrite,
}: {
  draft: InspectionConfig
  setDraft: SetDraft
  canWrite: boolean
}) {
  const t = useT(inspectionCopy)
  const [addOpen, setAddOpen] = useState(false)
  const [pagination, setPagination] = useState<PaginationState>({ pageIndex: 0, pageSize: 25 })

  const patch = useCallback((id: string, partial: Partial<InspectionCheck>) => {
    setDraft((d) => (d ? { ...d, checks: d.checks.map((c) => (c.id === id ? { ...c, ...partial } : c)) } : d))
  }, [setDraft])

  const remove = useCallback(async (id: string) => {
    const ok = await confirmDialog({ message: t('confirmDeleteCheck', { id }), danger: true })
    if (ok) setDraft((d) => (d ? { ...d, checks: d.checks.filter((c) => c.id !== id) } : d))
  }, [setDraft, t])

  const columns = useMemo<ColumnDef<DataGridFeatures, InspectionCheck>[]>(
    () => checkColumns(t, { patch, remove: (id) => void remove(id), canWrite }),
    [t, patch, remove, canWrite],
  )

  const table = useTable({
    features: dataGridFeatures,
    columns,
    data: draft.checks,
    pageCount: Math.max(1, Math.ceil(draft.checks.length / pagination.pageSize)),
    getRowId: (row) => row.id,
    autoResetPageIndex: false,
    state: { pagination },
    onPaginationChange: setPagination,
  })

  return (
    <>
      <DataGrid
        table={table}
        recordCount={draft.checks.length}
        emptyMessage={t('noChecks')}
        tableLayout={{ dense: true, rowBorder: true, columnsResizable: false, columnsMovable: false }}
        tableClassNames={{
          edgeCell: 'first:ps-(--frame-panel-header-px) last:pe-(--frame-panel-header-px)',
        }}
      >
        <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col">
          <FrameHeader className="flex-row items-center justify-between gap-3">
            <FrameTitle>{t('checksCard')}</FrameTitle>
            <GatedButton gate="config.manage" size="sm" variant="outline" onClick={() => setAddOpen(true)}>
              <HugeiconsIcon icon={PlusIcon} strokeWidth={2} className="size-3.5" />
              {t('addCheck')}
            </GatedButton>
          </FrameHeader>
          <FramePanel className="min-h-0 flex-1 bg-card p-0! shadow-none!">
            <DataGridScrollArea>
              <DataGridTable />
            </DataGridScrollArea>
          </FramePanel>
          {draft.checks.length > 25 && (
            <FrameFooter>
              <DataGridPagination sizes={[25, 50, 100]} className="py-0" />
            </FrameFooter>
          )}
        </Frame>
      </DataGrid>

      <AddCheckDialog
        open={addOpen}
        existingIds={draft.checks.map((c) => c.id)}
        onClose={() => setAddOpen(false)}
        onAdd={(check) => {
          setDraft((d) => (d ? { ...d, checks: [...d.checks, check] } : d))
          setAddOpen(false)
        }}
      />
    </>
  )
}

function checkColumns(
  t: Translate<InspectionKey>,
  { patch, remove, canWrite }: {
    patch: (id: string, partial: Partial<InspectionCheck>) => void
    remove: (id: string) => void
    canWrite: boolean
  },
): ColumnDef<DataGridFeatures, InspectionCheck>[] {
  const isMetric = (c: InspectionCheck) => c.type === 'metric_threshold'
  return [
    {
      id: 'id',
      accessorKey: 'id',
      header: ({ column }) => <DataGridColumnHeader title={t('colId')} column={column} />,
      size: 150,
      cell: ({ row }) => (
        <div className="flex min-w-0 flex-col gap-1">
          <code className="font-mono text-xs break-all">{row.original.id}</code>
          <span className="text-xs text-muted-foreground">{t(CHECK_TYPE_KEY[row.original.type])}</span>
        </div>
      ),
    },
    {
      id: 'item_key',
      accessorKey: 'item_key',
      header: ({ column }) => <DataGridColumnHeader title={t('colItemKey')} column={column} />,
      size: 200,
      meta: { cellClassName: 'max-w-[16rem]' },
      cell: ({ row }) => (
        <code className="block truncate font-mono text-xs text-muted-foreground" title={row.original.item_key}>
          {row.original.item_key || '—'}
        </code>
      ),
    },
    {
      id: 'host_group',
      header: ({ column }) => <DataGridColumnHeader title={t('colHostGroup')} column={column} />,
      size: 180,
      enableSorting: false,
      cell: ({ row }) => (
        <Input
          value={row.original.host_group}
          onChange={(e) => patch(row.original.id, { host_group: e.target.value })}
          placeholder={t('allHostGroups')}
          aria-label={`${t('colHostGroup')} · ${row.original.id}`}
          disabled={!canWrite}
          className="h-7 text-xs"
        />
      ),
    },
    {
      id: 'comparator',
      header: ({ column }) => <DataGridColumnHeader title={t('colComparator')} column={column} />,
      size: 96,
      enableSorting: false,
      cell: ({ row }) => isMetric(row.original) ? (
        <ComparatorSelect
          value={row.original.comparator}
          onChange={(v) => patch(row.original.id, { comparator: v })}
          disabled={!canWrite}
          label={`${t('colComparator')} · ${row.original.id}`}
        />
      ) : <span className="text-xs text-muted-foreground">—</span>,
    },
    {
      id: 'threshold',
      header: ({ column }) => <DataGridColumnHeader title={t('colThreshold')} column={column} />,
      size: 100,
      enableSorting: false,
      cell: ({ row }) => isMetric(row.original) ? (
        <Input
          type="number"
          value={Number.isFinite(row.original.threshold) ? row.original.threshold : ''}
          onChange={(e) => patch(row.original.id, { threshold: e.target.value === '' ? 0 : Number(e.target.value) })}
          aria-label={`${t('colThreshold')} · ${row.original.id}`}
          disabled={!canWrite}
          className="h-7 text-xs tabular-nums"
        />
      ) : <span className="text-xs text-muted-foreground">—</span>,
    },
    {
      id: 'severity',
      header: ({ column }) => <DataGridColumnHeader title={t('colSeverity')} column={column} />,
      size: 110,
      enableSorting: false,
      cell: ({ row }) => (
        <SeveritySelect
          value={row.original.severity}
          onChange={(v) => patch(row.original.id, { severity: v })}
          disabled={!canWrite}
          label={`${t('colSeverity')} · ${row.original.id}`}
        />
      ),
    },
    {
      id: 'enabled',
      header: ({ column }) => <DataGridColumnHeader title={t('colEnabled')} column={column} />,
      size: 72,
      enableSorting: false,
      cell: ({ row }) => (
        <Switch
          checked={row.original.enabled}
          onCheckedChange={(v) => patch(row.original.id, { enabled: v })}
          aria-label={`${t('colEnabled')} · ${row.original.id}`}
          disabled={!canWrite}
        />
      ),
    },
    {
      id: 'actions',
      header: '',
      size: 48,
      enableSorting: false,
      meta: { cellClassName: 'text-right' },
      cell: ({ row }) => (
        <GatedButton
          gate="config.manage"
          variant="ghost"
          size="icon-sm"
          title={t('deleteCheck', { id: row.original.id })}
          aria-label={t('deleteCheck', { id: row.original.id })}
          className="text-muted-foreground hover:text-destructive"
          onClick={() => remove(row.original.id)}
        >
          <HugeiconsIcon icon={Delete02Icon} strokeWidth={2} className="size-3.5" />
        </GatedButton>
      ),
    },
  ]
}

const EMPTY_CHECK: InspectionCheck = {
  id: '',
  type: 'metric_threshold',
  item_key: '',
  comparator: 'gt',
  threshold: 80,
  host_group: '',
  enabled: true,
  severity: 'high',
}

function AddCheckDialog({
  open, existingIds, onClose, onAdd,
}: {
  open: boolean
  existingIds: string[]
  onClose: () => void
  onAdd: (check: InspectionCheck) => void
}) {
  const t = useT(inspectionCopy)
  const [check, setCheck] = useState<InspectionCheck>(EMPTY_CHECK)
  const [keyOptions, setKeyOptions] = useState<string[]>([])
  const [keysLoading, setKeysLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    if (!open) {
      setCheck(EMPTY_CHECK)
      setKeyOptions([])
      setErr(null)
    }
  }, [open])

  function patch(p: Partial<InspectionCheck>) {
    setCheck((c) => ({ ...c, ...p }))
  }

  async function loadKeys() {
    setKeysLoading(true)
    setErr(null)
    try {
      const keys = await api.inspectionItemKeys(check.host_group)
      setKeyOptions(keys)
      toast.success(t('keysLoaded', { n: keys.length }))
    } catch (e) {
      setErr(errMsg(e))
    } finally {
      setKeysLoading(false)
    }
  }

  function submit() {
    const normalized: InspectionCheck = {
      ...check,
      id: check.id.trim(),
      item_key: check.type === 'metric_threshold' ? check.item_key.trim() : '',
    }
    const e = validateCheck(normalized, existingIds)
    if (e) { setErr(t(CHECK_ERROR_KEY[e])); return }
    onAdd(normalized)
  }

  const isMetric = check.type === 'metric_threshold'

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{t('newCheckTitle')}</DialogTitle>
          <DialogDescription>{t('newCheckDesc')}</DialogDescription>
        </DialogHeader>
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => { e.preventDefault(); submit() }}
        >
          <Field>
            <FieldLabel htmlFor="new-check-id">{t('checkId')}</FieldLabel>
            <Input
              id="new-check-id"
              value={check.id}
              onChange={(e) => patch({ id: e.target.value })}
              placeholder="if_errors_high"
              className="font-mono text-xs"
              autoFocus
            />
          </Field>
          <Field>
            <FieldLabel htmlFor="new-check-type">{t('checkType')}</FieldLabel>
            <Select value={check.type} onValueChange={(v) => v && patch({ type: v as InspectionCheckType })}>
              <SelectTrigger id="new-check-type" className="w-full">
                <SelectValue>{(v) => t(CHECK_TYPE_KEY[v as InspectionCheckType] ?? 'typeMetric')}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                {CHECK_TYPES.map((ct) => (
                  <SelectItem key={ct} value={ct}>
                    <span className="flex flex-col whitespace-normal">
                      <span>{t(CHECK_TYPE_KEY[ct])}</span>
                      <span className="text-xs text-muted-foreground">{t(CHECK_TYPE_DESC_KEY[ct])}</span>
                    </span>
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field>
            <FieldLabel>{t('hostGroup')}</FieldLabel>
            <IndexCombobox
              value={check.host_group}
              onChange={(v) => patch({ host_group: v })}
              placeholder={t('allHostGroups')}
            />
            <FieldDescription>{t('checkHostGroupHint')}</FieldDescription>
          </Field>
          {isMetric && (
            <Field>
              <FieldLabel htmlFor="new-check-key">{t('itemKey')}</FieldLabel>
              <div className="flex items-center gap-2">
                <Input
                  id="new-check-key"
                  value={check.item_key}
                  onChange={(e) => patch({ item_key: e.target.value })}
                  placeholder="net.if.in.errors[*]"
                  className="flex-1 font-mono text-xs"
                  list="inspection-item-key-options"
                />
                <datalist id="inspection-item-key-options">
                  {keyOptions.map((k) => <option key={k} value={k} />)}
                </datalist>
                <Button type="button" variant="outline" size="sm" onClick={() => void loadKeys()} disabled={keysLoading}>
                  {keysLoading && <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-3.5 animate-spin" />}
                  {keysLoading ? t('loadingKeys') : t('loadKeys')}
                </Button>
              </div>
            </Field>
          )}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            {isMetric && (
              <Field>
                <FieldLabel htmlFor="new-check-cmp">{t('comparator')}</FieldLabel>
                <ComparatorSelect
                  id="new-check-cmp"
                  value={check.comparator}
                  onChange={(v) => patch({ comparator: v })}
                  label={t('comparator')}
                />
              </Field>
            )}
            {isMetric && (
              <Field>
                <FieldLabel htmlFor="new-check-thr">{t('threshold')}</FieldLabel>
                <Input
                  id="new-check-thr"
                  type="number"
                  value={Number.isFinite(check.threshold) ? check.threshold : ''}
                  onChange={(e) => patch({ threshold: e.target.value === '' ? NaN : Number(e.target.value) })}
                  className="tabular-nums"
                />
              </Field>
            )}
            <Field>
              <FieldLabel htmlFor="new-check-sev">{t('severity')}</FieldLabel>
              <SeveritySelect
                id="new-check-sev"
                value={check.severity}
                onChange={(v) => patch({ severity: v })}
                label={t('severity')}
              />
            </Field>
          </div>
          {err && (
            <Alert variant="destructive">
              <AlertDescription><p>{err}</p></AlertDescription>
            </Alert>
          )}
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={onClose}>{t('cancel')}</Button>
            <Button type="submit">{t('add')}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/* ---------------- 3. Templates ---------------- */

function TemplatesTab({
  draft, setDraft, canWrite,
}: {
  draft: InspectionConfig
  setDraft: SetDraft
  canWrite: boolean
}) {
  const t = useT(inspectionCopy)
  const [selectedId, setSelectedId] = useState(draft.templates[0]?.id ?? '')
  const selected = draft.templates.find((x) => x.id === selectedId) ?? draft.templates[0] ?? null

  function patch(partial: Partial<InspectionTemplate>) {
    if (!selected) return
    setDraft((d) => (d
      ? { ...d, templates: d.templates.map((x) => (x.id === selected.id ? { ...x, ...partial } : x)) }
      : d))
  }

  function addTemplate() {
    const tpl: InspectionTemplate = {
      id: newId('tpl'),
      title: t('newTemplateTitle'),
      sections: [...SECTIONS],
      ai_tone_prompt: t('defaultTone'),
      alert_severity: 'high',
    }
    setDraft((d) => (d ? { ...d, templates: [...d.templates, tpl] } : d))
    setSelectedId(tpl.id)
  }

  async function removeTemplate() {
    if (!selected || draft.templates.length <= 1) return
    const ok = await confirmDialog({ message: t('confirmDeleteTemplate', { name: selected.title }), danger: true })
    if (!ok) return
    const fallback = draft.templates.find((x) => x.id !== selected.id)?.id ?? 'default'
    setDraft((d) => (d
      ? {
          ...d,
          templates: d.templates.filter((x) => x.id !== selected.id),
          tasks: d.tasks.map((task) => (task.template === selected.id ? { ...task, template: fallback } : task)),
        }
      : d))
    setSelectedId(fallback)
  }

  if (!selected) return null
  const idp = `tpl-${selected.id}`

  return (
    <SettingsCard
      title={t('templateCard')}
      actions={
        <>
          <Select value={selected.id} onValueChange={(v) => v && setSelectedId(String(v))}>
            <SelectTrigger className="w-[200px]" aria-label={t('templatePick')}>
              <SelectValue>{(v) => draft.templates.find((x) => x.id === v)?.title ?? String(v ?? '')}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              {draft.templates.map((tpl) => (
                <SelectItem key={tpl.id} value={tpl.id}>{tpl.title}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <GatedButton gate="config.manage" size="sm" variant="outline" onClick={addTemplate}>
            <HugeiconsIcon icon={PlusIcon} strokeWidth={2} className="size-3.5" />
            {t('addTemplate')}
          </GatedButton>
          <GatedButton
            gate="config.manage"
            variant="ghost"
            size="icon-sm"
            title={t('deleteTemplate')}
            aria-label={t('deleteTemplate')}
            className="text-muted-foreground hover:text-destructive"
            disabled={draft.templates.length <= 1}
            onClick={() => void removeTemplate()}
          >
            <HugeiconsIcon icon={Delete02Icon} strokeWidth={2} className="size-3.5" />
          </GatedButton>
        </>
      }
    >
      <SettingField title={t('templateTitle')} labelFor={`${idp}-title`}>
        <Input
          id={`${idp}-title`}
          value={selected.title}
          onChange={(e) => patch({ title: e.target.value })}
          disabled={!canWrite}
        />
      </SettingField>
      <SettingField title={t('sections')} contentClassName="@md/field-group:w-auto @md/field-group:flex-1">
        <ToggleGroup
          multiple
          value={selected.sections}
          onValueChange={(v: string[]) => patch({ sections: SECTIONS.filter((s) => v.includes(s)) })}
          variant="outline"
          size="sm"
          aria-label={t('sections')}
          disabled={!canWrite}
          className="flex-wrap justify-start"
        >
          {SECTIONS.map((s) => (
            <ToggleGroupItem key={s} value={s} className="text-xs">{t(SECTION_KEY[s])}</ToggleGroupItem>
          ))}
        </ToggleGroup>
      </SettingField>
      <SettingField title={t('alertSeverity')} hint={t('alertSeverityHint')} labelFor={`${idp}-sev`}>
        <SeveritySelect
          id={`${idp}-sev`}
          value={selected.alert_severity ?? 'high'}
          onChange={(v) => patch({ alert_severity: v })}
          disabled={!canWrite}
          label={t('alertSeverity')}
        />
      </SettingField>
      <SettingField
        title={t('aiTone')}
        hint={t('aiToneHint')}
        labelFor={`${idp}-tone`}
        contentClassName="@md/field-group:w-auto @md/field-group:flex-1"
        last
      >
        <Textarea
          id={`${idp}-tone`}
          value={selected.ai_tone_prompt}
          onChange={(e) => patch({ ai_tone_prompt: e.target.value })}
          disabled={!canWrite}
          className="min-h-[100px] text-sm"
        />
      </SettingField>
    </SettingsCard>
  )
}

/* ---------------- 4. Channels ---------------- */

function ChannelsTab({
  draft, setDraft, canWrite, targets, targetsError,
}: {
  draft: InspectionConfig
  setDraft: SetDraft
  canWrite: boolean
  targets: NotifyTargetSummary[] | null
  targetsError: string | null
}) {
  const t = useT(inspectionCopy)

  const rows: EntityRow[] = (targets ?? []).map((tg) => ({
    id: tg.id,
    icon: (
      <IconTile variant="soft" size="sm" className="mt-0.5 shrink-0">
        <HugeiconsIcon icon={SentIcon} strokeWidth={2} aria-hidden="true" />
      </IconTile>
    ),
    title: tg.name || tg.id,
    meta: <code className="font-mono text-xs">{tg.id}</code>,
    action: (
      <span className="flex shrink-0 items-center gap-1.5">
        <Badge size="sm" variant="secondary" className="font-mono">{tg.channel}</Badge>
        <Badge size="sm" variant={tg.enabled !== false ? 'success-light' : 'secondary'}>
          {tg.enabled !== false ? t('enabled') : t('disabled')}
        </Badge>
      </span>
    ),
  }))

  function addInline() {
    const ch: InspectionChannel = { id: newId('feishu'), type: 'feishu', webhook_url: '', secret: '' }
    setDraft((d) => (d ? { ...d, channels: [...d.channels, ch] } : d))
  }

  return (
    <div className="flex flex-col gap-5">
      {targets === null ? (
        <BlockLoading />
      ) : targetsError ? (
        <BlockError message={t('targetsFailed', { msg: targetsError })} />
      ) : rows.length === 0 ? (
        <Frame dense className="w-full">
          <FrameHeader className="gap-0.5">
            <FrameTitle>{t('targetsCard')}</FrameTitle>
            <FrameDescription className="text-xs">{t('targetsEmpty')}</FrameDescription>
          </FrameHeader>
          <FrameFooter>
            <Link to="/notify" className={cn(buttonVariants({ variant: 'outline', size: 'sm' }), 'w-fit')}>
              {t('manageTargets')}
              <HugeiconsIcon icon={ArrowRight01Icon} strokeWidth={2} className="size-3.5" />
            </Link>
          </FrameFooter>
        </Frame>
      ) : (
        <EntityList
          title={t('targetsCard')}
          hint={t('targetsCardHint')}
          rows={rows}
          footer={
            <Link to="/notify" className={cn(buttonVariants({ variant: 'outline', size: 'lg' }), 'w-full')}>
              {t('manageTargets')}
              <HugeiconsIcon icon={ArrowRight01Icon} strokeWidth={2} className="size-3.5" />
            </Link>
          }
        />
      )}

      {/* 早期的巡检自带 webhook：新配置走「对外通道」，这块默认收起；已经配过的直接展开。 */}
      <AdvancedSection label={t('inlineCard')} defaultOpen={draft.channels.length > 0} testId="inspection-inline-webhooks">
        <Frame dense className="w-full min-w-0">
          <FrameHeader className="flex-row flex-wrap items-center justify-between gap-2">
            <FrameTitle className="flex items-center gap-1.5">
              {t('inlineCard')}
              <HintTip text={t('inlineCardHint')} />
            </FrameTitle>
            <GatedButton gate="config.manage" size="sm" variant="outline" onClick={addInline}>
              <HugeiconsIcon icon={PlusIcon} strokeWidth={2} className="size-3.5" />
              {t('addInline')}
            </GatedButton>
          </FrameHeader>
          {draft.channels.length === 0 ? (
            <FramePanel>
              <p className="text-sm text-muted-foreground">{t('noInline')}</p>
            </FramePanel>
          ) : (
            draft.channels.map((ch) => (
              <FramePanel key={ch.id} className="p-0!">
                <InlineChannel channel={ch} setDraft={setDraft} canWrite={canWrite} />
              </FramePanel>
            ))
          )}
        </Frame>
      </AdvancedSection>
    </div>
  )
}

function InlineChannel({
  channel, setDraft, canWrite,
}: {
  channel: InspectionChannel
  setDraft: SetDraft
  canWrite: boolean
}) {
  const t = useT(inspectionCopy)
  const [testing, setTesting] = useState(false)
  const idp = `ch-${channel.id}`

  function patch(partial: Partial<InspectionChannel>) {
    setDraft((d) => (d
      ? { ...d, channels: d.channels.map((c) => (c.id === channel.id ? { ...c, ...partial } : c)) }
      : d))
  }

  async function remove() {
    const ok = await confirmDialog({ message: t('confirmDeleteChannel', { id: channel.id }), danger: true })
    if (!ok) return
    setDraft((d) => (d
      ? {
          ...d,
          channels: d.channels.filter((c) => c.id !== channel.id),
          tasks: d.tasks.map((task) => ({ ...task, channels: task.channels.filter((x) => x !== channel.id) })),
        }
      : d))
  }

  async function test() {
    setTesting(true)
    try {
      const r = await api.testInspectionNotify(channel)
      if (r.ok) toast.success(t('testSent'))
      else toast.error(t('testFailed', { msg: r.error ?? '' }))
    } catch (e) {
      toast.error(t('testFailed', { msg: errMsg(e) }))
    } finally {
      setTesting(false)
    }
  }

  return (
    <FieldGroup className="gap-0">
      <SettingField title={t('webhookUrl')} labelFor={`${idp}-url`}>
        <Input
          id={`${idp}-url`}
          value={channel.webhook_url}
          onChange={(e) => patch({ webhook_url: e.target.value })}
          placeholder={
            channel.webhook_set
              ? t('webhookSet', { host: channel.webhook_host || '' })
              : 'https://open.feishu.cn/open-apis/bot/v2/hook/…'
          }
          disabled={!canWrite}
          className="font-mono text-xs"
        />
      </SettingField>
      <SettingField title={t('secret')} hint={t('secretHint')} labelFor={`${idp}-secret`}>
        <Input
          id={`${idp}-secret`}
          type="password"
          value={channel.secret}
          onChange={(e) => patch({ secret: e.target.value })}
          autoComplete="new-password"
          placeholder={channel.secret_set ? t('secretSet') : t('secretUnset')}
          disabled={!canWrite || channel.clear_secret}
        />
        {channel.secret_set && (
          <label className="mt-2 flex items-center gap-2 text-xs text-muted-foreground">
            <Checkbox
              checked={!!channel.clear_secret}
              onCheckedChange={(v) => patch({ clear_secret: v === true, secret: '' })}
              disabled={!canWrite}
            />
            {t('clearSecret')}
          </label>
        )}
      </SettingField>
      <div className="flex items-center justify-between gap-2 px-4 py-3">
        <code className="font-mono text-xs text-muted-foreground">{channel.id}</code>
        <div className="flex items-center gap-2">
          <GatedButton
            gate="config.manage"
            variant="outline"
            size="sm"
            onClick={() => void test()}
            disabled={testing || !(channel.webhook_url || channel.webhook_set)}
          >
            {testing && <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-3.5 animate-spin" />}
            {testing ? t('testing') : t('test')}
          </GatedButton>
          <GatedButton
            gate="config.manage"
            variant="ghost"
            size="icon-sm"
            title={t('deleteChannel', { id: channel.id })}
            aria-label={t('deleteChannel', { id: channel.id })}
            className="text-muted-foreground hover:text-destructive"
            onClick={() => void remove()}
          >
            <HugeiconsIcon icon={Delete02Icon} strokeWidth={2} className="size-3.5" />
          </GatedButton>
        </div>
      </div>
    </FieldGroup>
  )
}

/* ---------------- 5. History ---------------- */

const STATUS_KEY: Record<string, InspectionKey> = { ok: 'stOk', degraded: 'stDegraded', fail: 'stFail' }
const STATUS_VARIANT: Record<string, 'success-light' | 'warning-light' | 'destructive-light'> = {
  ok: 'success-light', degraded: 'warning-light', fail: 'destructive-light',
}

function StatusBadge({ status }: { status: string }) {
  const t = useT(inspectionCopy)
  const key = STATUS_KEY[status]
  return (
    <Badge size="sm" variant={STATUS_VARIANT[status] ?? 'secondary'}>
      {key ? t(key) : status}
    </Badge>
  )
}

function formatTime(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(uiLocale())
}

function HistoryTab({ refreshKey, onOpen }: { refreshKey: number; onOpen: (id: string) => void }) {
  const t = useT(inspectionCopy)
  const [rows, setRows] = useState<InspectionReportRow[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [pagination, setPagination] = useState<PaginationState>({ pageIndex: 0, pageSize: 25 })

  useEffect(() => {
    let live = true
    api.listInspectionReports({ limit: 100 })
      .then((r) => { if (live) { setRows(r); setError(null) } })
      .catch((e: unknown) => { if (live) { setRows([]); setError(errMsg(e)) } })
    return () => { live = false }
  }, [refreshKey])

  const columns = useMemo<ColumnDef<DataGridFeatures, InspectionReportRow>[]>(() => [
    {
      id: 'created_at',
      accessorKey: 'created_at',
      header: ({ column }) => <DataGridColumnHeader title={t('colTime')} column={column} />,
      size: 170,
      cell: ({ row }) => (
        <span className="font-mono text-xs tabular-nums whitespace-nowrap">{formatTime(row.original.created_at)}</span>
      ),
    },
    {
      id: 'task_name',
      accessorKey: 'task_name',
      header: ({ column }) => <DataGridColumnHeader title={t('colTask')} column={column} />,
      size: 180,
      cell: ({ row }) => <span className="text-sm">{row.original.task_name || row.original.task_id}</span>,
    },
    {
      id: 'status',
      accessorKey: 'status',
      header: ({ column }) => <DataGridColumnHeader title={t('colStatus')} column={column} />,
      size: 110,
      cell: ({ row }) => <StatusBadge status={row.original.status} />,
    },
    {
      id: 'severity_max',
      accessorKey: 'severity_max',
      header: ({ column }) => <DataGridColumnHeader title={t('colSeverityMax')} column={column} />,
      size: 100,
      cell: ({ row }) => (row.original.findings_count > 0
        ? <SeverityBadge severity={row.original.severity_max} />
        : <span className="text-xs text-muted-foreground">—</span>),
    },
    {
      id: 'findings_count',
      accessorKey: 'findings_count',
      header: ({ column }) => <DataGridColumnHeader title={t('colFindings')} column={column} />,
      size: 80,
      cell: ({ row }) => <span className="font-mono text-xs tabular-nums">{row.original.findings_count}</span>,
    },
    {
      id: 'summary',
      header: ({ column }) => <DataGridColumnHeader title={t('colSummary')} column={column} />,
      size: 360,
      enableSorting: false,
      meta: { cellClassName: 'max-w-[28rem]' },
      cell: ({ row }) => (
        <span className="line-clamp-2 text-xs text-muted-foreground" title={row.original.summary}>
          {row.original.summary}
        </span>
      ),
    },
    {
      id: 'actions',
      header: '',
      size: 72,
      enableSorting: false,
      meta: { cellClassName: 'text-right' },
      cell: ({ row }) => (
        <Button variant="ghost" size="sm" onClick={() => onOpen(row.original.id)}>
          {t('view')}
        </Button>
      ),
    },
  ], [t, onOpen])

  const data = rows ?? []
  const table = useTable({
    features: dataGridFeatures,
    columns,
    data,
    pageCount: Math.max(1, Math.ceil(data.length / pagination.pageSize)),
    getRowId: (row) => row.id,
    autoResetPageIndex: false,
    state: { pagination },
    onPaginationChange: setPagination,
  })

  if (rows === null) return <BlockLoading />
  if (error) return <BlockError message={t('historyFailed', { msg: error })} />
  if (rows.length === 0) {
    return (
      <Empty className="border border-dashed">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <HugeiconsIcon icon={WorkHistoryIcon} strokeWidth={2} />
          </EmptyMedia>
          <EmptyTitle>{t('historyEmptyTitle')}</EmptyTitle>
          <EmptyDescription>{t('historyEmptyDesc')}</EmptyDescription>
        </EmptyHeader>
      </Empty>
    )
  }

  return (
    <DataGrid
      table={table}
      recordCount={rows.length}
      tableLayout={{ dense: true, rowBorder: true, columnsResizable: false, columnsMovable: false }}
      tableClassNames={{
        edgeCell: 'first:ps-(--frame-panel-header-px) last:pe-(--frame-panel-header-px)',
      }}
    >
      <Frame dense spacing="sm" className="flex w-full min-w-0 flex-col">
        <FrameHeader>
          <FrameTitle>{t('historyCard')}</FrameTitle>
        </FrameHeader>
        <FramePanel className="min-h-0 flex-1 bg-card p-0! shadow-none!">
          <DataGridScrollArea>
            <DataGridTable />
          </DataGridScrollArea>
        </FramePanel>
        <FrameFooter>
          <DataGridPagination sizes={[25, 50, 100]} info={t('paginationInfo')} className="py-0" />
        </FrameFooter>
      </Frame>
    </DataGrid>
  )
}

/* ---------------- Report dialog ---------------- */

function ReportDialog({ report, onClose }: { report: InspectionReport | null; onClose: () => void }) {
  const t = useT(inspectionCopy)

  async function copy() {
    if (!report) return
    try {
      await navigator.clipboard.writeText(report.markdown)
      toast.success(t('copied'))
    } catch {
      toast.error(t('copyFailed'))
    }
  }

  function download() {
    if (!report) return
    const blob = new Blob([report.markdown], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = reportFilename(report.task_id, report.created_at)
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  }

  return (
    <Dialog open={report !== null} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-3xl">
        {report && (
          <>
            <DialogHeader>
              <DialogTitle>{report.task_name || t('reportTitle')}</DialogTitle>
              <DialogDescription className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-xs tabular-nums">{formatTime(report.created_at)}</span>
                <StatusBadge status={report.status} />
                {report.findings_count > 0 && <SeverityBadge severity={report.severity_max} />}
                <span className="text-xs">{t('findingsCount', { n: report.findings_count })}</span>
              </DialogDescription>
            </DialogHeader>
            {report.summary && (
              <p className="rounded-md bg-muted/50 px-3 py-2.5 text-sm leading-relaxed">{report.summary}</p>
            )}
            <div className="flex items-center justify-end gap-2">
              <Button variant="outline" size="sm" onClick={() => void copy()}>
                <HugeiconsIcon icon={CopyIcon} strokeWidth={2} className="size-3.5" />
                {t('copy')}
              </Button>
              <Button size="sm" onClick={download}>
                <HugeiconsIcon icon={Download01Icon} strokeWidth={2} className="size-3.5" />
                {t('download')}
              </Button>
            </div>
            <Separator />
            <Markdown>{report.markdown}</Markdown>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}
