<script setup>
import { computed, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import StatusPill from '../components/StatusPill.vue'
import {
  benchData,
  bytesMib,
  dateTime,
  number,
  percent,
  runGpu,
  runStatus,
  secondsPerPage,
  shortId,
  transportLabel,
  transportMeta,
  transportOf,
} from '../data/bench'

const query = ref('')
const transport = ref('all')
const subset = ref('all')
const backend = ref('all')
const status = ref('all')
const sort = ref('newest')

const subsets = computed(() => [...new Set(benchData.runs.map((run) => run.subset).filter(Boolean))].sort())
const transports = computed(() => [...new Set(benchData.runs.map(transportOf))].sort())

// Throughput and cost are ~3x apart between calling conventions, so ranking a
// mixed list by those columns compares two different things.
const crossTransportSort = computed(
  () =>
    transport.value === 'all' &&
    ['throughput', 'cost', 'latency'].includes(sort.value) &&
    transports.value.length > 1,
)
const backends = computed(() =>
  [...new Set(benchData.runs.map((run) => run.meta?.backend).filter(Boolean))].sort(),
)

const filteredRuns = computed(() => {
  const needle = query.value.trim().toLowerCase()
  const rows = benchData.runs.filter((run) => {
    const matchesQuery =
      !needle ||
      [run.case_id, run.subset, run.meta?.backend, run.meta?.effort]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(needle))
    const matchesTransport = transport.value === 'all' || transportOf(run) === transport.value
    const matchesSubset = subset.value === 'all' || run.subset === subset.value
    const matchesBackend = backend.value === 'all' || run.meta?.backend === backend.value
    const matchesStatus = status.value === 'all' || runStatus(run).tone === status.value
    return matchesQuery && matchesTransport && matchesSubset && matchesBackend && matchesStatus
  })

  return rows.sort((a, b) => {
    if (sort.value === 'throughput') return Number(b.task?.pages_per_s || 0) - Number(a.task?.pages_per_s || 0)
    if (sort.value === 'latency') return Number(a.task?.latency_p95_s || Infinity) - Number(b.task?.latency_p95_s || Infinity)
    if (sort.value === 'cost') return Number(a.cost?.cost_per_1000_pages || Infinity) - Number(b.cost?.cost_per_1000_pages || Infinity)
    return new Date(b.meta?.completed_utc || 0) - new Date(a.meta?.completed_utc || 0)
  })
})

function resetFilters() {
  query.value = ''
  transport.value = 'all'
  subset.value = 'all'
  backend.value = 'all'
  status.value = 'all'
  sort.value = 'newest'
}
</script>

<template>
  <div class="page-content runs-page">
    <section class="page-lead compact">
      <div>
        <span class="section-kicker">EXPERIMENT REGISTRY</span>
        <h2>每一次运行，都保留参数、资源和原始证据。</h2>
        <p>按用例、数据子集或后端筛选，点击任意行进入任务级详情。</p>
      </div>
      <div class="registry-count">
        <strong>{{ filteredRuns.length }}</strong>
        <span>/ {{ benchData.runs.length }} CASES</span>
      </div>
    </section>

    <section class="filter-bar" aria-label="用例筛选">
      <label class="search-field">
        <AppIcon name="search" :size="18" />
        <input v-model="query" type="search" placeholder="搜索 case、subset 或 backend" />
      </label>
      <label>
        <span>调用方式</span>
        <select v-model="transport">
          <option value="all">全部方式</option>
          <option v-for="item in transports" :key="item" :value="item">
            {{ transportLabel(item) }}
          </option>
        </select>
      </label>
      <label>
        <span>数据子集</span>
        <select v-model="subset">
          <option value="all">全部子集</option>
          <option v-for="item in subsets" :key="item" :value="item">{{ item }}</option>
        </select>
      </label>
      <label>
        <span>后端</span>
        <select v-model="backend">
          <option value="all">全部后端</option>
          <option v-for="item in backends" :key="item" :value="item">{{ item }}</option>
        </select>
      </label>
      <label>
        <span>状态</span>
        <select v-model="status">
          <option value="all">全部状态</option>
          <option value="success">通过</option>
          <option value="warning">部分异常</option>
          <option value="danger">失败</option>
        </select>
      </label>
      <label>
        <span>排序</span>
        <select v-model="sort">
          <option value="newest">最近完成</option>
          <option value="throughput">吞吐最高</option>
          <option value="latency">P95 最低</option>
          <option value="cost">单位成本最低</option>
        </select>
      </label>
      <button class="quiet-button" type="button" @click="resetFilters">重置</button>
    </section>

    <p v-if="crossTransportSort" class="filter-warning">
      <AppIcon name="alert" :size="16" />
      当前把两种调用方式排在同一个榜里。CLI 每个文档含约 10.5 s 进程开销，
      与直连 API 的吞吐、延迟和成本不可直接比较——先在「调用方式」里选定一种再排序。
    </p>

    <section class="data-table-shell">
      <div class="data-table-scroll">
        <table class="data-table runs-table">
          <thead>
            <tr>
              <th>状态 / 用例</th>
              <th>配置</th>
              <th class="numeric">成功率</th>
              <th class="numeric">吞吐</th>
              <th class="numeric">P95 延迟</th>
              <th class="numeric">GPU / 显存</th>
              <th class="numeric">千页成本</th>
              <th>完成时间</th>
              <th aria-label="进入详情"></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="run in filteredRuns" :key="run.case_id">
              <td class="run-identity">
                <StatusPill v-bind="runStatus(run)" />
                <RouterLink :to="`/runs/${encodeURIComponent(run.case_id)}`" :title="run.case_id">
                  {{ shortId(run.case_id, 44) }}
                </RouterLink>
                <small>{{ run.subset }}</small>
              </td>
              <td class="config-cell">
                <strong>
                  {{ run.meta?.backend || '—' }}
                  <span
                    class="transport-tag"
                    :class="`is-${transportOf(run)}`"
                    :title="transportMeta[transportOf(run)]?.full"
                  >{{ transportLabel(transportOf(run)) }}</span>
                </strong>
                <small>
                  {{ run.meta?.effort || '—' }} · c{{ run.meta?.concurrency ?? '—' }} ·
                  r{{ run.meta?.repeats ?? '—' }} · w{{ run.params?.processing_window ?? '—' }}
                </small>
              </td>
              <td class="numeric">{{ percent(run.task?.success_rate) }}</td>
              <td class="numeric metric-cell">
                <strong>{{ number(run.task?.pages_per_s, 4) }}</strong>
                <small>pages/s · {{ secondsPerPage(run.task?.pages_per_s) }} s/page</small>
              </td>
              <td class="numeric metric-cell">
                <strong>{{ number(run.task?.latency_p95_s, 2) }}</strong>
                <small>seconds</small>
              </td>
              <td class="numeric metric-cell">
                <strong>{{ number(runGpu(run).gpu_util_mean_pct, 1) }}%</strong>
                <small>{{ bytesMib(runGpu(run).memory_peak_mib) }}</small>
              </td>
              <td class="numeric metric-cell">
                <strong>{{ number(run.cost?.cost_per_1000_pages, 2) }}</strong>
                <small>money / 1k</small>
              </td>
              <td class="date-cell">
                {{ dateTime(run.meta?.completed_utc) }}
              </td>
              <td>
                <RouterLink
                  :to="`/runs/${encodeURIComponent(run.case_id)}`"
                  class="table-arrow"
                  aria-label="查看用例详情"
                >
                  <AppIcon name="chevron" :size="17" />
                </RouterLink>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="!filteredRuns.length" class="empty-state">
        <AppIcon name="search" :size="26" />
        <h3>没有匹配的用例</h3>
        <p>换一个关键词或清空筛选条件。</p>
        <button class="quiet-button" type="button" @click="resetFilters">清空筛选</button>
      </div>
    </section>
  </div>
</template>
