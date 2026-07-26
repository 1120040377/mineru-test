const fallback = {
  generated_utc: null,
  workspace: 'mineru-test',
  environment: {},
  manifests: { subsets: [] },
  runs: [],
  comparisons: [],
  recommendation: {},
  conclusions: [],
  docs: [],
}

export const benchData = Object.freeze(window.BENCH_DATA || fallback)

export const runById = new Map(benchData.runs.map((run) => [run.case_id, run]))

export function getRun(caseId) {
  return runById.get(caseId)
}

export function getComparison(kind) {
  return benchData.comparisons.find((item) => item.kind === kind)
}

export function getComparisonById(id) {
  return benchData.comparisons.find((item) => item.id === id)
}

/**
 * Throughput differs about threefold between the two calling conventions, so
 * anything that ranks or charts runs has to say which one it is showing.
 */
export const transportMeta = {
  api: {
    label: '直连 API',
    full: '常驻 HTTP 会话直连 API',
    note: '生产调用方式',
    tone: 'primary',
  },
  cli: {
    label: 'CLI 进程',
    full: '每个文档启动一个 mineru 进程',
    note: '含每文档约 10.5 s 进程开销',
    tone: 'muted',
  },
}

export function transportOf(run) {
  return run?.transport || run?.meta?.transport || 'cli'
}

export function transportLabel(transport) {
  return transportMeta[transport]?.label || transport || '—'
}

export const recommendation = benchData.recommendation || {}

export function activeConclusions() {
  return benchData.conclusions.filter((item) => !item.retracted)
}

export function retractedConclusions() {
  return benchData.conclusions.filter((item) => item.retracted)
}

export function conclusionById(id) {
  return benchData.conclusions.find((item) => item.conclusion_id === id)
}

export function number(value, digits = 2) {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) return '—'
  return new Intl.NumberFormat('zh-CN', {
    maximumFractionDigits: digits,
    minimumFractionDigits: 0,
  }).format(parsed)
}

/** Fixed decimals so a column of numbers lines up instead of ragging. */
export function fixed(value, digits = 2) {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) return '—'
  return new Intl.NumberFormat('zh-CN', {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits,
    useGrouping: false,
  }).format(parsed)
}

export function percent(value, digits = 1, ratio = true) {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) return '—'
  const normalized = ratio ? parsed * 100 : parsed
  return `${number(normalized, digits)}%`
}

export function secondsPerPage(value, digits = 2) {
  const parsed = Number(value)
  if (!Number.isFinite(parsed) || parsed <= 0) return '—'
  return number(1 / parsed, digits)
}

export function bytesMib(value) {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) return '—'
  return parsed >= 1024 ? `${number(parsed / 1024, 1)} GiB` : `${number(parsed, 0)} MiB`
}

export function dateTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date)
}

export function shortId(value, max = 34) {
  if (!value || value.length <= max) return value || '—'
  return `${value.slice(0, max - 7)}…${value.slice(-6)}`
}

export function runGpu(run) {
  return Object.values(run?.gpus || {})[0] || {}
}

export function runStatus(run) {
  if (!run?.task) return { tone: 'neutral', label: '无数据' }
  if (Number(run.task.success_rate) === 1 && Number(run.task.valid_output_rate) === 1) {
    return { tone: 'success', label: '通过' }
  }
  if (Number(run.task.success_rate) >= 0.95) return { tone: 'warning', label: '部分异常' }
  return { tone: 'danger', label: '失败' }
}

export function qualityConclusions() {
  return benchData.conclusions.filter((item) =>
    ['C015', 'C016', 'C017'].includes(item.conclusion_id),
  )
}

export const dimensionLabels = {
  concurrency: '并发容量',
  'param-sweep': '参数扫描',
  paired: '路径配对',
  transport: '调用方式',
  determinism: '输出可复现性',
}
