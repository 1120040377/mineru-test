<script setup>
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import LineChart from '../components/LineChart.vue'
import MetricBlock from '../components/MetricBlock.vue'
import StatusPill from '../components/StatusPill.vue'
import {
  benchData,
  conclusionById,
  dateTime,
  fixed,
  getComparisonById,
  number,
  qualityConclusions,
  recommendation,
  retractedConclusions,
  runStatus,
  secondsPerPage,
  shortId,
  transportLabel,
  transportMeta,
} from '../data/bench'

// The capacity curve is only meaningful within one calling convention, so the
// chart tracks an explicit transport instead of whichever sweep sorts first.
const curveTransport = ref('api')
const concurrencySweeps = computed(() =>
  benchData.comparisons.filter((item) => item.kind === 'concurrency'),
)
const concurrency = computed(
  () =>
    concurrencySweeps.value.find((item) => item.transport === curveTransport.value) ||
    concurrencySweeps.value[0],
)
const concurrencyRows = computed(() => concurrency.value?.summary?.runs || [])
const availableTransports = computed(() =>
  concurrencySweeps.value.map((item) => item.transport).filter(Boolean),
)

const transportComparison = computed(() => getComparisonById('transport-perf30'))
const transportPairs = computed(() => transportComparison.value?.summary?.runs || [])
const singleTransportPair = computed(() =>
  transportPairs.value.find((row) => Number(row.concurrency) === 1),
)

const latestRuns = computed(() =>
  [...benchData.runs]
    .sort((a, b) => new Date(b.meta?.completed_utc || 0) - new Date(a.meta?.completed_utc || 0))
    .slice(0, 5),
)
const taskTotal = computed(() =>
  benchData.runs.reduce((total, run) => total + Number(run.task?.tasks || 0), 0),
)
const passedRuns = computed(
  () => benchData.runs.filter((run) => runStatus(run).tone === 'success').length,
)
const qualities = computed(() => qualityConclusions())

const budgets = computed(() =>
  (recommendation.latency_budgets || []).filter((row) => row.concurrency !== null),
)
const headlineBudget = computed(
  () => budgets.value.find((row) => row.budget_s === 20) || budgets.value[0],
)

// Never headline a conclusion that has been superseded.
const featuredConclusions = computed(() =>
  ['C018', 'C019', 'C024']
    .map((id) => conclusionById(id))
    .filter((item) => item && !item.retracted),
)
const retracted = computed(() => retractedConclusions())

function qualityLabel(id) {
  return {
    C015: '文本块编辑距离',
    C016: '表格 TEDS',
    C017: '阅读顺序编辑距离',
  }[id] || id
}

function qualityNote(id) {
  return id === 'C016' ? '越高越好' : '越低越好'
}
</script>

<template>
  <div class="page-content overview-page">
    <section class="overview-intro">
      <div>
        <span class="section-kicker">RESULTS AT A GLANCE</span>
        <h2>把性能、质量与成本放在同一张决策桌上。</h2>
        <p>所有数字均来自已落盘的运行结果；每条判断都能反查到证据文件与筛选条件。</p>
      </div>
      <RouterLink to="/evidence" class="text-action">
        查看证据链 <AppIcon name="arrow" :size="17" />
      </RouterLink>
    </section>

    <section class="recommendation-band">
      <div class="recommendation-copy">
        <span class="recommendation-label">
          生产推荐 · {{ transportMeta.api.full }}
        </span>
        <h3>
          窗口 <em>128</em>，并发按 P95 预算取值
          <template v-if="headlineBudget">
            （≤{{ headlineBudget.budget_s }}s 取 <em>{{ headlineBudget.concurrency }}</em>）
          </template>
        </h3>
        <p>
          并发没有唯一最优值。吞吐在并发
          <strong>{{ recommendation.saturation_concurrency }}</strong>
          之后饱和，峰值 {{ number(recommendation.peak?.pages_per_s, 4) }} 页/s
          （约 {{ number(recommendation.peak?.pages_per_hour, 0) }} 页/小时），
          再加并发只增加排队。
        </p>
        <RouterLink to="/capacity" class="text-action recommendation-link">
          按你的文档构成算产能 <AppIcon name="arrow" :size="17" />
        </RouterLink>
        <table class="budget-table">
          <thead>
            <tr><th>P95 上限</th><th>并发</th><th>页/s</th><th>千页成本</th></tr>
          </thead>
          <tbody>
            <tr
              v-for="row in budgets"
              :key="row.budget_s"
              :class="{ 'is-headline': row.budget_s === headlineBudget?.budget_s }"
            >
              <td>{{ row.budget_s }} s</td>
              <td><strong>{{ row.concurrency }}</strong></td>
              <td>{{ fixed(row.pages_per_s, 4) }}</td>
              <td>{{ fixed(row.cost_per_1000_pages, 4) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="recommendation-evidence">
        <div v-for="item in recommendation.parameters" :key="item.name">
          <span>{{ item.name }}</span>
          <p><strong>{{ item.value }}</strong> — {{ item.why }}</p>
        </div>
      </div>
    </section>

    <section v-if="singleTransportPair" class="transport-band">
      <div class="panel-heading">
        <div>
          <span class="section-kicker">CALLING CONVENTION</span>
          <h3>同样的机器，换个调用方式，吞吐差 {{ number(singleTransportPair.throughput_ratio, 2) }} 倍</h3>
        </div>
        <RouterLink to="/comparisons">看完整对比</RouterLink>
      </div>
      <div class="transport-grid">
        <div class="transport-card is-muted">
          <span>{{ transportMeta.cli.label }}</span>
          <strong>{{ number(singleTransportPair.cli_pages_per_s, 4) }}</strong>
          <small>页/s · P95 {{ number(singleTransportPair.cli_latency_p95_s, 2) }} s</small>
          <p>{{ transportMeta.cli.note }}</p>
        </div>
        <div class="transport-card is-primary">
          <span>{{ transportMeta.api.label }}</span>
          <strong>{{ number(singleTransportPair.api_pages_per_s, 4) }}</strong>
          <small>页/s · P95 {{ number(singleTransportPair.api_latency_p95_s, 2) }} s</small>
          <p>{{ transportMeta.api.note }}</p>
        </div>
        <p class="transport-note">
          差值来自每个文档的进程启动与退出，约
          {{ number(singleTransportPair.per_document_overhead_s, 2) }} s，与文档页数无关。
          此前按 CLI 得出的单页吞吐、成本与「瓶颈在 CPU」的判断都已按此修正。
        </p>
      </div>
    </section>

    <section class="metric-strip" aria-label="数据集概况">
      <MetricBlock label="实测用例" :value="benchData.runs.length" unit="cases" note="自动扫描 results/" />
      <MetricBlock label="累计任务" :value="number(taskTotal, 0)" unit="tasks" note="含重复测试" />
      <MetricBlock
        label="完整通过"
        :value="`${passedRuns}/${benchData.runs.length}`"
        note="成功且输出有效"
        tone="success"
      />
      <MetricBlock
        label="可追溯结论"
        :value="benchData.conclusions.length"
        unit="claims"
        note="指向原始证据"
      />
    </section>

    <div class="overview-grid">
      <section class="panel chart-panel performance-panel">
        <div class="panel-heading">
          <div>
            <span class="section-kicker">CAPACITY CURVE</span>
            <h3>吞吐先饱和，时延一直涨</h3>
          </div>
          <div class="transport-toggle" role="group" aria-label="选择调用方式">
            <button
              v-for="option in availableTransports"
              :key="option"
              type="button"
              :class="{ 'is-active': curveTransport === option }"
              :aria-pressed="curveTransport === option"
              @click="curveTransport = option"
            >
              {{ transportLabel(option) }}
            </button>
          </div>
        </div>
        <LineChart
          :points="concurrencyRows"
          x-key="concurrency"
          :series="[
            { key: 'pages_per_s', label: '页吞吐', color: '#16776f', digits: 4, format: 'throughput' },
            { key: 'latency_p95_s', label: 'P95 延迟', color: '#d16b3f', axis: 'right', format: 'seconds' },
          ]"
          :aria-label="`${transportLabel(curveTransport)} 调用方式下的并发、页吞吐和 P95 延迟折线图`"
        />
        <div class="chart-caption">
          <span v-for="row in budgets.slice(0, 3)" :key="row.budget_s">
            P95≤{{ row.budget_s }}s · 并发 {{ row.concurrency }} ·
            {{ number(row.pages_per_s, 4) }} pages/s
          </span>
          <p v-if="curveTransport === 'api'">
            当前显示生产路径。吞吐在并发 {{ recommendation.saturation_concurrency }} 之后饱和；
            计划里「P95 相对基线 +50%」的判据按 CLI 的延迟尺度标定，在这条曲线上会在并发 2
            就触发，不适合直接用于选型。
          </p>
          <p v-else>
            当前显示 CLI 进程调用，仅供对照：每个文档含约 10.5 s 进程开销，
            基线 P95 就已经是 {{ number(concurrencyRows[0]?.latency_p95_s, 2) }} s。
          </p>
        </div>
      </section>

      <section class="quality-panel">
        <div class="panel-heading">
          <div>
            <span class="section-kicker">QUALITY ANCHOR</span>
            <h3>OmniDocBench · 296 页困难集</h3>
          </div>
          <span class="plain-badge">quick_match</span>
        </div>
        <div class="quality-metrics">
          <div v-for="item in qualities" :key="item.conclusion_id" class="quality-item">
            <div>
              <span>{{ qualityLabel(item.conclusion_id) }}</span>
              <small>{{ qualityNote(item.conclusion_id) }}</small>
            </div>
            <strong>{{ number(item.metric_value, 4) }}</strong>
          </div>
        </div>
        <p class="quality-summary">
          当前最明显的改进空间在阅读顺序；表格结构恢复相对稳定。
        </p>
        <RouterLink to="/evidence" class="text-action">
          查看质量证据 <AppIcon name="arrow" :size="17" />
        </RouterLink>
      </section>
    </div>

    <div class="overview-lower">
      <section class="recent-runs">
        <div class="panel-heading">
          <div>
            <span class="section-kicker">RECENT RUNS</span>
            <h3>最近完成的实验</h3>
          </div>
          <RouterLink to="/runs">全部用例</RouterLink>
        </div>
        <div class="recent-list">
          <RouterLink
            v-for="run in latestRuns"
            :key="run.case_id"
            :to="`/runs/${encodeURIComponent(run.case_id)}`"
            class="recent-row"
          >
            <StatusPill v-bind="runStatus(run)" />
            <div class="recent-id">
              <strong :title="run.case_id">{{ shortId(run.case_id, 42) }}</strong>
              <span>
                <span
                  class="transport-tag"
                  :class="`is-${run.transport}`"
                  :title="transportMeta[run.transport]?.full"
                >{{ transportLabel(run.transport) }}</span>
                {{ run.subset }} · {{ dateTime(run.meta?.completed_utc) }}
              </span>
            </div>
            <div class="recent-metric">
              <strong>{{ number(run.task?.pages_per_s, 4) }}</strong>
              <span>pages/s · {{ secondsPerPage(run.task?.pages_per_s) }} s/page</span>
            </div>
            <div class="recent-metric">
              <strong>{{ number(run.task?.latency_p95_s, 2) }}</strong>
              <span>P95 s</span>
            </div>
            <AppIcon name="chevron" :size="17" />
          </RouterLink>
        </div>
      </section>

      <section class="signal-list">
        <div class="panel-heading">
          <div>
            <span class="section-kicker">DECISION SIGNALS</span>
            <h3>三条值得先看的结论</h3>
          </div>
        </div>
        <article v-for="item in featuredConclusions" :key="item.conclusion_id">
          <span>{{ item.conclusion_id }}</span>
          <p>{{ item.claim }}</p>
          <small>{{ item.evidence_file }}</small>
        </article>

        <div v-if="retracted.length" class="retracted-block">
          <h4>
            <AppIcon name="alert" :size="16" />
            已被推翻的判断（{{ retracted.length }} 条，保留以备审计）
          </h4>
          <article v-for="item in retracted" :key="item.conclusion_id" class="is-retracted">
            <span>{{ item.conclusion_id }}</span>
            <p>{{ item.claim }}</p>
          </article>
        </div>
      </section>
    </div>
  </div>
</template>
