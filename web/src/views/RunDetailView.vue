<script setup>
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import BarChart from '../components/BarChart.vue'
import LineChart from '../components/LineChart.vue'
import MetricBlock from '../components/MetricBlock.vue'
import StatusPill from '../components/StatusPill.vue'
import {
  bytesMib,
  dateTime,
  getRun,
  number,
  percent,
  runGpu,
  runStatus,
  secondsPerPage,
} from '../data/bench'

const route = useRoute()
const tab = ref('performance')
const taskQuery = ref('')
const taskPage = ref(1)
const pageSize = 20

const run = computed(() => {
  const value = String(route.params.caseId || '')
  return getRun(value) || getRun(decodeURIComponent(value))
})

function zipSeries(series, keys) {
  const times = series?.t || []
  return times.map((time, index) => {
    const point = { t: time }
    keys.forEach((key) => {
      point[key] = series?.[key]?.[index]
    })
    return point
  })
}

const gpuSeries = computed(() =>
  zipSeries(run.value?.series?.gpu, ['gpu_util', 'gpu_mem_mib', 'gpu_power_w']),
)
const systemSeries = computed(() =>
  zipSeries(run.value?.series?.system, ['cpu_util', 'mem_used_mib', 'load1']),
)
const categories = computed(() =>
  Object.entries(run.value?.categories || {})
    .map(([name, values]) => ({ name, ...values }))
    .sort((a, b) => Number(b.latency_p95_s || 0) - Number(a.latency_p95_s || 0)),
)
const filteredTasks = computed(() => {
  const needle = taskQuery.value.trim().toLowerCase()
  const rows = run.value?.tasks || []
  if (!needle) return rows
  return rows.filter((task) =>
    [task.task_id, task.sample_id, task.category, task.error]
      .filter(Boolean)
      .some((value) => String(value).toLowerCase().includes(needle)),
  )
})
const pageCount = computed(() => Math.max(1, Math.ceil(filteredTasks.value.length / pageSize)))
const visibleTasks = computed(() => {
  const safePage = Math.min(taskPage.value, pageCount.value)
  const start = (safePage - 1) * pageSize
  return filteredTasks.value.slice(start, start + pageSize)
})
const parameterRows = computed(() =>
  Object.entries(run.value?.params || {}).filter(([, value]) => value !== null && value !== ''),
)

function changeTaskPage(delta) {
  taskPage.value = Math.min(pageCount.value, Math.max(1, taskPage.value + delta))
}
</script>

<template>
  <div v-if="run" class="page-content run-detail-page">
    <div class="detail-breadcrumb">
      <RouterLink to="/runs">实验用例</RouterLink>
      <span>/</span>
      <span>{{ run.case_id }}</span>
    </div>

    <section class="run-hero">
      <div>
        <StatusPill v-bind="runStatus(run)" />
        <h2>{{ run.case_id }}</h2>
        <p>
          {{ run.subset }} · {{ run.meta?.backend }} / {{ run.meta?.effort }} ·
          完成于 {{ dateTime(run.meta?.completed_utc) }}
        </p>
      </div>
      <div class="run-hero-hash">
        <span>MANIFEST SHA256</span>
        <code :title="run.provenance?.manifest_sha256">
          {{ run.provenance?.manifest_sha256 || '—' }}
        </code>
      </div>
    </section>

    <section class="metric-strip detail-metrics">
      <MetricBlock label="成功率" :value="percent(run.task?.success_rate)" note="valid output 同步校验" tone="success" />
      <MetricBlock
        label="页吞吐"
        :value="number(run.task?.pages_per_s, 4)"
        unit="pages/s"
        :note="`${secondsPerPage(run.task?.pages_per_s)} s/page · ${number(run.task?.docs_per_hour, 1)} docs/h`"
      />
      <MetricBlock label="P50 / P95" :value="`${number(run.task?.latency_p50_s, 2)} / ${number(run.task?.latency_p95_s, 2)}`" unit="s" note="任务端到端延迟" />
      <MetricBlock label="GPU 峰值显存" :value="bytesMib(runGpu(run).memory_peak_mib)" :note="`平均利用率 ${number(runGpu(run).gpu_util_mean_pct, 1)}%`" />
      <MetricBlock label="千页成本" :value="number(run.cost?.cost_per_1000_pages, 3)" unit="money" :note="`${number(run.energy?.pages_per_kwh, 0)} pages/kWh`" />
    </section>

    <nav class="detail-tabs" aria-label="用例详情分区">
      <button :class="{ active: tab === 'performance' }" @click="tab = 'performance'">性能与资源</button>
      <button :class="{ active: tab === 'tasks' }" @click="tab = 'tasks'">
        任务明细 <span>{{ run.task_total }}</span>
      </button>
      <button :class="{ active: tab === 'report' }" @click="tab = 'report'">参数与原始报告</button>
    </nav>

    <template v-if="tab === 'performance'">
      <div class="detail-chart-grid">
        <section class="panel chart-panel">
          <div class="panel-heading">
            <div>
              <span class="section-kicker">GPU TIMELINE</span>
              <h3>GPU 利用率与功耗</h3>
            </div>
            <span class="plain-badge">{{ run.series?.gpu_samples || 0 }} samples</span>
          </div>
          <LineChart
            :points="gpuSeries"
            x-key="t"
            :series="[
              { key: 'gpu_util', label: 'GPU 利用率', color: '#16776f', format: 'percent' },
              { key: 'gpu_power_w', label: '功耗 W', color: '#d16b3f', axis: 'right', digits: 1 },
            ]"
            aria-label="GPU 利用率和功耗时间序列"
          />
        </section>

        <section class="panel chart-panel">
          <div class="panel-heading">
            <div>
              <span class="section-kicker">SYSTEM TIMELINE</span>
              <h3>CPU 利用率与内存</h3>
            </div>
            <span class="plain-badge">{{ run.series?.system_samples || 0 }} samples</span>
          </div>
          <LineChart
            :points="systemSeries"
            x-key="t"
            :series="[
              { key: 'cpu_util', label: 'CPU 利用率', color: '#426c88', format: 'percent' },
              { key: 'mem_used_mib', label: '内存 MiB', color: '#a26b24', axis: 'right', digits: 0 },
            ]"
            aria-label="CPU 利用率和内存时间序列"
          />
        </section>
      </div>

      <div class="detail-lower-grid">
        <section class="panel category-panel">
          <div class="panel-heading">
            <div>
              <span class="section-kicker">CATEGORY LATENCY</span>
              <h3>按文档类型观察 P95</h3>
            </div>
          </div>
          <BarChart
            :points="categories"
            label-key="name"
            value-key="latency_p95_s"
            value-label="分类 P95 延迟"
            suffix=" s"
            :digits="2"
          />
        </section>

        <section class="panel resource-facts">
          <div class="panel-heading">
            <div>
              <span class="section-kicker">RESOURCE FACTS</span>
              <h3>资源峰值</h3>
            </div>
          </div>
          <dl>
            <div>
              <dt>GPU P95</dt>
              <dd>{{ number(runGpu(run).gpu_util_p95_pct, 1) }}%</dd>
            </div>
            <div>
              <dt>GPU 温度峰值</dt>
              <dd>{{ number(runGpu(run).temperature_peak_c, 0) }}°C</dd>
            </div>
            <div>
              <dt>CPU 平均 / P95</dt>
              <dd>{{ number(run.system?.cpu_mean_pct, 1) }}% / {{ number(run.system?.cpu_p95_pct, 1) }}%</dd>
            </div>
            <div>
              <dt>系统内存峰值</dt>
              <dd>{{ bytesMib(run.system?.memory_peak_mib) }}</dd>
            </div>
            <div>
              <dt>GPU 能耗</dt>
              <dd>{{ number(run.energy?.gpu_total_kwh, 4) }} kWh</dd>
            </div>
          </dl>
        </section>
      </div>
    </template>

    <section v-else-if="tab === 'tasks'" class="task-section">
      <div class="task-toolbar">
        <label class="search-field">
          <AppIcon name="search" :size="18" />
          <input v-model="taskQuery" type="search" placeholder="搜索 task、sample 或 category" @input="taskPage = 1" />
        </label>
        <span>
          显示 {{ visibleTasks.length }} / {{ filteredTasks.length }}
          <template v-if="run.tasks_truncated">（前端数据已截断）</template>
        </span>
      </div>
      <div class="data-table-shell">
        <div class="data-table-scroll">
          <table class="data-table tasks-table">
            <thead>
              <tr>
                <th>任务</th>
                <th>类别</th>
                <th class="numeric">耗时</th>
                <th class="numeric">页吞吐</th>
                <th class="numeric">输入 / 输出</th>
                <th>结果</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="task in visibleTasks" :key="task.task_id">
                <td class="task-id">
                  <strong>{{ task.task_id }}</strong>
                  <small :title="task.sample_id">{{ task.sample_id }}</small>
                </td>
                <td>{{ task.category }}</td>
                <td class="numeric">{{ number(task.duration_s, 3) }} s</td>
                <td class="numeric metric-cell">
                  <strong>{{ number(task.task_pages_per_s, 4) }}</strong>
                  <small>{{ secondsPerPage(task.task_pages_per_s) }} s/page</small>
                </td>
                <td class="numeric">{{ number(task.input_kb, 1) }} / {{ number(task.output_kb, 1) }} KB</td>
                <td>
                  <StatusPill
                    :tone="task.success && task.valid_output ? 'success' : 'danger'"
                    :label="task.success && task.valid_output ? '有效' : '异常'"
                  />
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      <div class="pagination">
        <button :disabled="taskPage <= 1" @click="changeTaskPage(-1)">上一页</button>
        <span>{{ taskPage }} / {{ pageCount }}</span>
        <button :disabled="taskPage >= pageCount" @click="changeTaskPage(1)">下一页</button>
      </div>
    </section>

    <div v-else class="report-grid">
      <section class="panel parameter-panel">
        <div class="panel-heading">
          <div>
            <span class="section-kicker">RECORDED PARAMETERS</span>
            <h3>API 启动参数</h3>
          </div>
        </div>
        <dl>
          <div v-for="[key, value] in parameterRows" :key="key">
            <dt>{{ key }}</dt>
            <dd>{{ value }}</dd>
          </div>
          <div>
            <dt>client_concurrency</dt>
            <dd>{{ run.meta?.concurrency }}</dd>
          </div>
          <div>
            <dt>repeats / warmup</dt>
            <dd>{{ run.meta?.repeats }} / {{ run.meta?.warmup }}</dd>
          </div>
        </dl>
      </section>

      <section class="panel provenance-panel">
        <div class="panel-heading">
          <div>
            <span class="section-kicker">PROVENANCE</span>
            <h3>数据来源</h3>
          </div>
        </div>
        <dl>
          <div><dt>Manifest</dt><dd>{{ run.provenance?.manifest }}</dd></div>
          <div><dt>Dataset commit</dt><dd>{{ run.provenance?.dataset_commits }}</dd></div>
          <div><dt>Unique sample IDs</dt><dd>{{ run.provenance?.unique_sample_ids }}</dd></div>
          <div><dt>Unique source SHA256</dt><dd>{{ run.provenance?.unique_source_sha256 }}</dd></div>
        </dl>
      </section>

      <section class="panel markdown-panel full-span">
        <div class="panel-heading">
          <div>
            <span class="section-kicker">ORIGINAL REPORT</span>
            <h3>运行报告</h3>
          </div>
        </div>
        <article class="markdown-body" v-html="run.report_html"></article>
      </section>
    </div>
  </div>

  <div v-else class="page-content not-found">
    <AppIcon name="alert" :size="30" />
    <h2>找不到这个用例</h2>
    <p>它可能已被移动，或当前数据快照尚未包含该目录。</p>
    <RouterLink to="/runs" class="primary-button">返回实验列表</RouterLink>
  </div>
</template>
