<script setup>
import { computed, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import BarChart from '../components/BarChart.vue'
import LineChart from '../components/LineChart.vue'
import StatusPill from '../components/StatusPill.vue'
import {
  benchData,
  dimensionLabels,
  fixed,
  number,
  secondsPerPage,
  transportLabel,
} from '../data/bench'

const selectedId = ref(benchData.comparisons[0]?.id || '')
const sampleOpen = ref(false)
const sampleQuery = ref('')
const sampleSort = ref('slowest')
const previewSample = ref(null)

const names = {
  'concurrency-sweep-api': {
    title: '并发容量 · 生产路径',
    subtitle: '直连 API，吞吐与尾延迟',
  },
  'concurrency-sweep-cli': {
    title: '并发容量 · CLI 对照',
    subtitle: '每文档一进程，仅供对照',
  },
  'transport-perf30': {
    title: '调用方式',
    subtitle: 'CLI 进程 vs 直连 API',
  },
  'window-sweep-long200-raster': {
    title: '处理窗口 · 200 页',
    subtitle: '有区分度的量程',
  },
  'window-sweep-long50-raster': {
    title: '处理窗口 · 50 页',
    subtitle: '50 页扫描 PDF',
  },
  'render-threads-long50-raster': {
    title: '渲染线程',
    subtitle: 'GPU 主导场景的阴性结果',
  },
  'native-vs-raster-c1-api': {
    title: '原生 vs 扫描 · 生产路径',
    subtitle: '30 组同页配对，直连 API',
  },
  'native-vs-raster-c1': {
    title: '原生 vs 扫描 · CLI 对照',
    subtitle: '30 组同页配对，仅供对照',
  },
  'output-determinism': {
    title: '输出可复现性',
    subtitle: '同参数重复运行的差异',
  },
}

const selected = computed(
  () => benchData.comparisons.find((item) => item.id === selectedId.value) || benchData.comparisons[0],
)
const selectedName = computed(() => names[selected.value?.id] || {
  title: selected.value?.id,
  subtitle: dimensionLabels[selected.value?.kind] || '对比实验',
})
const summaryRows = computed(() => selected.value?.summary?.runs || [])
const baselineRun = computed(() =>
  benchData.runs.find((run) => run.case_id === '3090-hybrid-medium-w64-c1-perf30'),
)
const baselineTasks = computed(() => {
  const entries = (baselineRun.value?.tasks || [])
    .filter((task) => task.phase === 'benchmark')
    .map((task) => [task.sample_id, task])
  return new Map(entries)
})
const perfSamples = computed(() => {
  const needle = sampleQuery.value.trim().toLowerCase()
  const rows = (benchData.manifests?.perf_samples || [])
    .map((sample) => ({ ...sample, task: baselineTasks.value.get(sample.sample_id) }))
    .filter((sample) => {
      if (!needle) return true
      return [sample.sample_id, sample.category, sample.subset, sample.language, sample.special_issues]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(needle))
    })
  return rows.sort((a, b) => {
    if (sampleSort.value === 'fastest') {
      return Number(a.task?.duration_s || Infinity) - Number(b.task?.duration_s || Infinity)
    }
    if (sampleSort.value === 'category') {
      return String(a.category).localeCompare(String(b.category), 'zh-CN')
    }
    return Number(b.task?.duration_s || 0) - Number(a.task?.duration_s || 0)
  })
})
const sampleStats = computed(() => {
  const durations = perfSamples.value
    .map((sample) => Number(sample.task?.duration_s))
    .filter((value) => Number.isFinite(value))
  if (!durations.length) return { min: null, max: null, mean: null }
  return {
    min: Math.min(...durations),
    max: Math.max(...durations),
    mean: durations.reduce((total, value) => total + value, 0) / durations.length,
  }
})

const pairedBars = computed(() => {
  const summary = selected.value?.summary || {}
  return [
    {
      label: summary.left_label || 'Left',
      throughput: summary.left_pages_per_s,
      perPage: Number(summary.left_pages_per_s) > 0 ? 1 / Number(summary.left_pages_per_s) : null,
      latency: summary.left_latency_p50_s,
      cost: summary.left_cost_per_1000_pages,
    },
    {
      label: summary.right_label || 'Right',
      throughput: summary.right_pages_per_s,
      perPage: Number(summary.right_pages_per_s) > 0 ? 1 / Number(summary.right_pages_per_s) : null,
      latency: summary.right_latency_p50_s,
      cost: summary.right_cost_per_1000_pages,
    },
  ]
})

function comparisonTone(item) {
  if (item.kind === 'determinism') return 'warning'
  if (item.kind === 'transport') return 'info'
  if (item.kind === 'paired') return 'info'
  if (item.summary?.decisive === false) return 'warning'
  return 'success'
}

function findingText(item) {
  if (item.kind === 'concurrency') {
    const runs = item.summary?.runs || []
    let saturation = null
    for (let index = 1; index < runs.length; index += 1) {
      if (runs[index].throughput_gain_vs_previous_pct < 10) {
        saturation = runs[index - 1].concurrency
        break
      }
    }
    const where = saturation ? `并发 ${saturation} 后吞吐饱和` : '扫描范围内未饱和'
    return `${transportLabel(item.transport)} · ${where}`
  }
  if (item.kind === 'transport') {
    const single = (item.summary?.runs || []).find((row) => Number(row.concurrency) === 1)
    return single ? `单并发吞吐相差 ${number(single.throughput_ratio, 2)} 倍` : '调用方式对比'
  }
  if (item.kind === 'determinism') {
    return `${item.summary?.differing_samples}/${item.summary?.comparable_samples} 样本重复运行结果不同`
  }
  if (item.kind === 'paired') {
    return `扫描版吞吐 ${number(item.summary?.right_throughput_delta_pct, 2)}%`
  }
  if (item.summary?.decisive) {
    return `最优有效值 ${item.summary.best_effective_value}，差异可判定`
  }
  return '参数差异未达到可判定阈值'
}
</script>

<template>
  <div class="page-content comparisons-page">
    <section class="page-lead compact">
      <div>
        <span class="section-kicker">COMPARATIVE ANALYSIS</span>
        <h2>先判断差异是否成立，再讨论哪个数字更大。</h2>
        <p>对比页同时保留绝对量、相对变化和统计判定，避免只看峰值做决策。</p>
      </div>
    </section>

    <div class="comparison-layout">
      <aside class="comparison-index">
        <span class="index-label">对比实验 · {{ benchData.comparisons.length }}</span>
        <button
          v-for="item in benchData.comparisons"
          :key="item.id"
          :class="{ active: selected?.id === item.id }"
          @click="selectedId = item.id"
        >
          <div>
            <strong>{{ names[item.id]?.title || item.id }}</strong>
            <small>{{ names[item.id]?.subtitle || item.kind }}</small>
          </div>
          <StatusPill
            :tone="comparisonTone(item)"
            :label="item.summary?.decisive === false ? '未判定' : item.kind === 'paired' ? '配对' : '已完成'"
          />
        </button>
      </aside>

      <section v-if="selected" class="comparison-stage">
        <header class="comparison-header">
          <div>
            <span>{{ selected.kind === 'param-sweep' ? selected.summary?.dimension : selected.kind }}</span>
            <h3>{{ selectedName.title }}</h3>
            <p>{{ selectedName.subtitle }}</p>
          </div>
          <div class="finding-chip">
            <AppIcon name="info" :size="18" />
            <span>{{ findingText(selected) }}</span>
          </div>
          <button
            v-if="selected.kind === 'concurrency' && perfSamples.length"
            class="sample-trigger"
            type="button"
            @click="sampleOpen = !sampleOpen"
          >
            <AppIcon name="evidence" :size="18" />
            {{ sampleOpen ? '收起样本集' : `查看 / 下载 ${perfSamples.length} 页困难集` }}
          </button>
        </header>

        <section
          v-if="selected.kind === 'concurrency' && sampleOpen && perfSamples.length"
          class="sample-library"
        >
          <div class="sample-library-head">
            <div>
              <span class="section-kicker">BENCHMARK INPUTS</span>
              <h3>server-perf-30 · 实际评测样本</h3>
              <p>
                实际输入为 30 张单页 PNG，不是 PDF。下方 PDF 是为浏览方便生成的一页派生文件；
                原始 PNG、SHA256 与单并发基线耗时均保留。
              </p>
            </div>
            <dl>
              <div><dt>Manifest</dt><dd>{{ selected.summary?.manifest_sha256 }}</dd></div>
              <div>
                <dt>单页耗时范围</dt>
                <dd>{{ number(sampleStats.min, 2) }}–{{ number(sampleStats.max, 2) }} s</dd>
              </div>
              <div><dt>平均单页耗时</dt><dd>{{ number(sampleStats.mean, 2) }} s/page</dd></div>
            </dl>
          </div>

          <div class="sample-toolbar">
            <label class="search-field">
              <AppIcon name="search" :size="18" />
              <input v-model="sampleQuery" type="search" placeholder="搜索 sample、类别或难点标签" />
            </label>
            <label>
              <span>排序</span>
              <select v-model="sampleSort">
                <option value="slowest">耗时从高到低</option>
                <option value="fastest">耗时从低到高</option>
                <option value="category">按类别</option>
              </select>
            </label>
            <span>{{ perfSamples.length }} / 30 samples</span>
          </div>

          <div class="sample-table-wrap">
            <table class="sample-table">
              <thead>
                <tr>
                  <th>页面预览</th>
                  <th>样本 / 输入格式</th>
                  <th>内容类型与难点</th>
                  <th class="numeric">单并发耗时</th>
                  <th>下载</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="sample in perfSamples" :key="sample.sample_id">
                  <td>
                    <button class="sample-thumb" type="button" @click="previewSample = sample">
                      <img :src="sample.source_url" :alt="`${sample.sample_id} 页面预览`" loading="lazy" />
                      <span>放大</span>
                    </button>
                  </td>
                  <td class="sample-identity">
                    <strong>{{ sample.sample_id }}</strong>
                    <span>
                      实际输入 · {{ sample.source_type }} ·
                      {{ number(sample.source_bytes / 1024, 0) }} KB
                    </span>
                    <code :title="sample.source_sha256">{{ sample.source_sha256 }}</code>
                  </td>
                  <td class="sample-tags">
                    <strong>{{ sample.category }}</strong>
                    <span>{{ sample.subset }} · {{ sample.language }} · {{ sample.layout }}</span>
                    <small v-if="sample.special_issues">{{ sample.special_issues }}</small>
                  </td>
                  <td class="numeric sample-runtime">
                    <strong>{{ number(sample.task?.duration_s, 2) }} s/page</strong>
                    <span>{{ number(sample.task?.task_pages_per_s, 4) }} pages/s</span>
                  </td>
                  <td>
                    <div class="sample-downloads">
                      <a :href="sample.pdf_url" :download="`${sample.sample_id}.pdf`">
                        下载 PDF
                      </a>
                      <a :href="sample.source_url" :download="`${sample.sample_id}.png`">
                        原始 PNG
                      </a>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <template v-if="selected.kind === 'concurrency'">
          <section class="comparison-hero-chart">
            <div class="panel-heading">
              <div>
                <span class="section-kicker">THROUGHPUT / TAIL LATENCY</span>
                <h3>吞吐曲线与 P95 代价</h3>
              </div>
            </div>
            <LineChart
              :points="summaryRows"
              x-key="concurrency"
              :series="[
                { key: 'pages_per_s', label: 'pages/s', color: '#16776f', digits: 4, format: 'throughput' },
                { key: 'latency_p95_s', label: 'P95', color: '#d16b3f', axis: 'right', format: 'seconds' },
              ]"
            />
          </section>

          <div class="comparison-metric-grid">
            <section class="panel">
              <div class="panel-heading">
                <div><span class="section-kicker">UNIT ECONOMICS</span><h3>千页成本</h3></div>
              </div>
              <BarChart
                :points="summaryRows"
                label-key="concurrency"
                value-key="cost_per_1000_pages"
                value-label="不同并发的千页成本"
                color="#426c88"
                :digits="3"
              />
            </section>
            <section class="panel">
              <div class="panel-heading">
                <div><span class="section-kicker">RESOURCE PRESSURE</span><h3>CPU 平均利用率</h3></div>
              </div>
              <BarChart
                :points="summaryRows"
                label-key="concurrency"
                value-key="cpu_mean_pct"
                value-label="不同并发的 CPU 平均利用率"
                color="#a26b24"
                :digits="1"
                suffix="%"
              />
            </section>
          </div>
        </template>

        <template v-else-if="selected.kind === 'param-sweep'">
          <section class="comparison-hero-chart">
            <div class="panel-heading">
              <div>
                <span class="section-kicker">PARAMETER RESPONSE</span>
                <h3>参数变化与单次均值</h3>
              </div>
              <StatusPill
                :tone="selected.summary?.decisive ? 'success' : 'warning'"
                :label="selected.summary?.decisive ? '差异可判定' : '差异未判定'"
              />
            </div>
            <LineChart
              :points="summaryRows"
              x-key="parameter_value"
              :series="[
                { key: 'repeat_mean_s', label: '单次均值', color: '#d16b3f', format: 'seconds' },
                { key: 'mean_pages_per_s', label: '页吞吐', color: '#16776f', axis: 'right', digits: 4, format: 'throughput' },
              ]"
            />
          </section>

          <section class="sweep-facts">
            <div>
              <span>最佳有效值</span>
              <strong>{{ selected.summary?.best_effective_value }}</strong>
            </div>
            <div>
              <span>次优有效值</span>
              <strong>{{ selected.summary?.runner_up_effective_value }}</strong>
            </div>
            <div>
              <span>均值差</span>
              <strong>{{ number(selected.summary?.gap_s, 3) }} s</strong>
            </div>
            <div>
              <span>95% 半宽</span>
              <strong>{{ number(selected.summary?.gap_95_half_width_s, 3) }} s</strong>
            </div>
          </section>
        </template>

        <template v-else-if="selected.kind === 'transport'">
          <section class="transport-compare-table">
            <table class="data-table">
              <thead>
                <tr>
                  <th>并发</th>
                  <th class="numeric">页/s · CLI</th>
                  <th class="numeric">页/s · API</th>
                  <th class="numeric">倍数</th>
                  <th class="numeric">P95 · CLI</th>
                  <th class="numeric">P95 · API</th>
                  <th class="numeric">GPU-P95 · CLI</th>
                  <th class="numeric">GPU-P95 · API</th>
                  <th class="numeric">每文档开销</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in summaryRows" :key="row.concurrency">
                  <td><strong>c{{ row.concurrency }}</strong></td>
                  <td class="numeric">{{ fixed(row.cli_pages_per_s, 4) }}</td>
                  <td class="numeric">{{ fixed(row.api_pages_per_s, 4) }}</td>
                  <td class="numeric"><strong>{{ fixed(row.throughput_ratio, 2) }}×</strong></td>
                  <td class="numeric">{{ fixed(row.cli_latency_p95_s, 2) }}</td>
                  <td class="numeric">{{ fixed(row.api_latency_p95_s, 2) }}</td>
                  <td class="numeric">{{ fixed(row.cli_gpu_util_p95_pct, 1) }}%</td>
                  <td class="numeric">{{ fixed(row.api_gpu_util_p95_pct, 1) }}%</td>
                  <td class="numeric">{{ fixed(row.per_document_overhead_s, 2) }} s</td>
                </tr>
              </tbody>
            </table>
          </section>
        </template>

        <template v-else-if="selected.kind === 'determinism'">
          <section class="paired-summary">
            <div class="paired-headline">
              <span>REPEAT DIVERGENCE</span>
              <strong>{{ selected.summary?.differing_samples }}</strong>
              <p>/ {{ selected.summary?.comparable_samples }} 个样本在重复之间产出不同</p>
            </div>
            <div class="paired-delta">
              <div>
                <span>差异占比</span>
                <strong>{{ number(selected.summary?.differing_ratio * 100, 2) }}%</strong>
              </div>
              <div>
                <span>最低相似度</span>
                <strong>{{ number(selected.summary?.min_similarity, 4) }}</strong>
              </div>
              <div>
                <span>相似度中位</span>
                <strong>{{ number(selected.summary?.median_similarity, 4) }}</strong>
              </div>
            </div>
          </section>
        </template>

        <template v-else>
          <section class="paired-summary">
            <div class="paired-headline">
              <span>PAIRED SAMPLE RESULT</span>
              <strong>{{ selected.summary?.pair_count }}</strong>
              <p>组相同 sample_id 的原生与扫描 PDF</p>
            </div>
            <div class="paired-delta">
              <div>
                <span>扫描版吞吐变化</span>
                <strong>{{ number(selected.summary?.right_throughput_delta_pct, 2) }}%</strong>
              </div>
              <div>
                <span>逐页耗时比中位数</span>
                <strong>{{ number(selected.summary?.paired_ratio_median, 4) }}×</strong>
              </div>
              <div>
                <span>扫描更慢 / 更快</span>
                <strong>{{ selected.summary?.right_slower_pairs }} / {{ selected.summary?.right_faster_pairs }}</strong>
              </div>
            </div>
          </section>

          <div class="comparison-metric-grid paired-charts">
            <section class="panel">
              <div class="panel-heading">
                <div><span class="section-kicker">THROUGHPUT</span><h3>页吞吐</h3></div>
              </div>
              <BarChart
                :points="pairedBars"
                label-key="label"
                value-key="throughput"
                secondary-key="perPage"
                secondary-suffix=" s/page"
                :digits="4"
              />
            </section>
            <section class="panel">
              <div class="panel-heading">
                <div><span class="section-kicker">MEDIAN LATENCY</span><h3>P50 延迟</h3></div>
              </div>
              <BarChart
                :points="pairedBars"
                label-key="label"
                value-key="latency"
                color="#d16b3f"
                suffix=" s"
                :digits="2"
              />
            </section>
          </div>
        </template>

        <details class="comparison-report">
          <summary>
            <span>查看原始对比报告</span>
            <AppIcon name="chevron" :size="18" />
          </summary>
          <article class="markdown-body" v-html="selected.report_html"></article>
        </details>
      </section>
    </div>

    <div v-if="previewSample" class="sample-preview" role="dialog" aria-modal="true">
      <button class="sample-preview-scrim" aria-label="关闭预览" @click="previewSample = null"></button>
      <section>
        <header>
          <div>
            <span>ACTUAL BENCHMARK INPUT · {{ previewSample.source_type }}</span>
            <h3>{{ previewSample.sample_id }}</h3>
          </div>
          <button class="icon-button" aria-label="关闭预览" @click="previewSample = null">
            <AppIcon name="close" />
          </button>
        </header>
        <div class="sample-preview-body">
          <img :src="previewSample.source_url" :alt="`${previewSample.sample_id} 原始页面`" />
        </div>
        <footer>
          <div>
            <strong>{{ previewSample.category }}</strong>
            <span>
              单并发 {{ number(previewSample.task?.duration_s, 2) }} s/page ·
              {{ number(previewSample.task?.task_pages_per_s, 4) }} pages/s
            </span>
          </div>
          <a :href="previewSample.pdf_url" :download="`${previewSample.sample_id}.pdf`">
            下载派生 PDF
          </a>
          <a :href="previewSample.source_url" :download="`${previewSample.sample_id}.png`">
            下载原始 PNG
          </a>
        </footer>
      </section>
    </div>
  </div>
</template>
