<script setup>
import { computed, reactive, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import { benchData, fixed, number } from '../data/bench'

const model = benchData.capacity || {}
const types = computed(() => model.types || [])

// Page shares, not document counts: a 200-page file and a single page contribute
// very differently to the same "one document".
const mix = reactive({})
types.value.forEach((item) => {
  mix[item.key] = 0
})

const presets = [
  {
    id: 'balanced',
    label: '四类各占四分之一',
    note: '没有分布数据时的中性假设',
    shares: { 'single-native': 25, 'single-raster': 25, 'long200-native': 25, 'long200-raster': 25 },
  },
  {
    id: 'pessimistic',
    label: '全扫描件',
    note: '单页扫描与 200 页扫描各半',
    shares: { 'single-raster': 50, 'long200-raster': 50 },
  },
  {
    id: 'optimistic',
    label: '全原生文字',
    note: '单页原生与 200 页原生各半',
    shares: { 'single-native': 50, 'long200-native': 50 },
  },
  {
    id: 'hard',
    label: '全是困难单页',
    note: '公式表格密集，最坏情况',
    shares: { 'single-hard': 100 },
  },
]

const activePreset = ref('balanced')

function applyPreset(preset) {
  activePreset.value = preset.id
  types.value.forEach((item) => {
    mix[item.key] = preset.shares[item.key] || 0
  })
}
applyPreset(presets[0])

function onManualChange() {
  activePreset.value = 'custom'
}

const totalShare = computed(() =>
  types.value.reduce((sum, item) => sum + Number(mix[item.key] || 0), 0),
)

/**
 * Effective seconds per page at the recommended three slots. Single-page inputs
 * take the measured c3 scaling; long documents take the ceiling implied by how
 * busy the GPU already is at concurrency 1, which is an optimistic bound rather
 * than a measurement.
 */
function effectiveSecondsPerPage(item) {
  const gain = item.group === 'long' ? model.long_gain_ceiling : model.short_gain
  if (!gain) return item.seconds_per_page
  return item.seconds_per_page / gain
}

const weighted = computed(() => {
  if (!totalShare.value) return null
  let seconds = 0
  types.value.forEach((item) => {
    const share = Number(mix[item.key] || 0) / totalShare.value
    seconds += share * effectiveSecondsPerPage(item)
  })
  return seconds
})

const hoursPerDay = ref(8)
const marginPct = ref(20)

const capacity = computed(() => {
  if (!weighted.value) return null
  const raw = (hoursPerDay.value * 3600) / weighted.value
  return {
    secondsPerPage: weighted.value,
    pagesPerHour: 3600 / weighted.value,
    rawPages: raw,
    plannedPages: raw * (1 - marginPct.value / 100),
  }
})

// The background queue holds one long document at a time, so its drain rate is a
// hard ceiling independent of the page mix.
const longTypes = computed(() => types.value.filter((item) => item.group === 'long'))
const drainRates = computed(() =>
  longTypes.value.map((item) => ({
    ...item,
    perHour: 3600 / item.document_seconds,
    perDay: (hoursPerDay.value * 3600) / item.document_seconds,
  })),
)

const basisLabel = { measured: '实测', estimated: '折算' }
</script>

<template>
  <div class="page-content capacity-page">
    <section class="page-lead compact">
      <div>
        <span class="section-kicker">CAPACITY PLANNING</span>
        <h2>这台机器能吃多少量，取决于你送进来的是什么。</h2>
        <p>
          各类文档的每页成本相差近 7 倍，所以容量不是一个数字，而是一个跟输入构成有关的函数。
          下面的服务率来自实测用例，构成由你自己填。
        </p>
      </div>
    </section>

    <section v-if="!types.length" class="panel">
      <p>尚未生成容量模型：需要 api 调用方式的用例与调用方式对比结果。</p>
    </section>

    <template v-else>
      <section class="panel capacity-rates">
        <div class="panel-heading">
          <div>
            <span class="section-kicker">SERVICE RATE</span>
            <h3>各类文档的单份耗时</h3>
          </div>
          <span class="plain-badge">单并发 · 生产调用方式</span>
        </div>
        <div class="data-table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>输入形态</th>
                <th class="numeric">单份耗时</th>
                <th class="numeric">s / 页</th>
                <th class="numeric">3 槽下 s / 页</th>
                <th class="numeric">GPU 均值</th>
                <th>数据来源</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in types" :key="item.key">
                <td>
                  <strong>{{ item.label }}</strong>
                  <small v-if="item.note" class="row-note">{{ item.note }}</small>
                </td>
                <td class="numeric">{{ fixed(item.document_seconds, 2) }} s</td>
                <td class="numeric">{{ fixed(item.seconds_per_page, 3) }}</td>
                <td class="numeric">
                  <strong>{{ fixed(effectiveSecondsPerPage(item), 3) }}</strong>
                </td>
                <td class="numeric">{{ fixed(item.gpu_util_mean_pct, 1) }}%</td>
                <td>
                  <span class="basis-tag" :class="`is-${item.basis}`">
                    {{ basisLabel[item.basis] }}
                  </span>
                  <code>{{ item.case_id }}</code>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="capacity-footnote">
          「折算」= cli 用例实测耗时减去实测的每文档进程开销 {{ fixed(model.overhead_s, 2) }} s。
          3 槽换算：单页用实测的 {{ fixed(model.short_gain, 2) }}× 放大，
          长文档用 GPU 利用率倒推的上限 {{ fixed(model.long_gain_ceiling, 2) }}×——
          <strong>后者没有实测支撑，是乐观值</strong>。
        </p>
      </section>

      <section class="panel capacity-calc">
        <div class="panel-heading">
          <div>
            <span class="section-kicker">YOUR MIX</span>
            <h3>按页数占比填写你的输入构成</h3>
          </div>
          <div class="preset-row">
            <button
              v-for="preset in presets"
              :key="preset.id"
              type="button"
              :class="{ 'is-active': activePreset === preset.id }"
              :title="preset.note"
              @click="applyPreset(preset)"
            >
              {{ preset.label }}
            </button>
          </div>
        </div>

        <div class="mix-grid">
          <label v-for="item in types" :key="item.key" class="mix-row">
            <span class="mix-label">{{ item.label }}</span>
            <input
              v-model.number="mix[item.key]"
              type="range"
              min="0"
              max="100"
              step="5"
              @input="onManualChange"
            />
            <input
              v-model.number="mix[item.key]"
              type="number"
              min="0"
              max="100"
              step="5"
              class="mix-number"
              @input="onManualChange"
            />
            <span class="mix-unit">%</span>
          </label>
        </div>

        <div class="calc-controls">
          <label>
            <span>每天有效运行</span>
            <input v-model.number="hoursPerDay" type="number" min="1" max="24" step="1" />
            <small>小时</small>
          </label>
          <label>
            <span>规划余量</span>
            <input v-model.number="marginPct" type="number" min="0" max="60" step="5" />
            <small>%</small>
          </label>
          <p v-if="!totalShare" class="calc-hint">占比合计为 0，先选一个预设或填入比例。</p>
          <p v-else class="calc-hint">
            占比合计 {{ totalShare }}%，按归一化处理，不必凑满 100。
          </p>
        </div>

        <div v-if="capacity" class="capacity-result">
          <div>
            <span>加权每页耗时</span>
            <strong>{{ fixed(capacity.secondsPerPage, 3) }}</strong>
            <small>秒 / 页</small>
          </div>
          <div>
            <span>每小时</span>
            <strong>{{ number(capacity.pagesPerHour, 0) }}</strong>
            <small>页</small>
          </div>
          <div>
            <span>{{ hoursPerDay }} 小时理论值</span>
            <strong>{{ number(capacity.rawPages, 0) }}</strong>
            <small>页</small>
          </div>
          <div class="is-headline">
            <span>扣 {{ marginPct }}% 余量后按此规划</span>
            <strong>{{ number(capacity.plannedPages, 0) }}</strong>
            <small>页</small>
          </div>
        </div>
      </section>

      <section class="panel capacity-risk">
        <div class="panel-heading">
          <div>
            <span class="section-kicker">QUEUE CEILING</span>
            <h3>后台队列的排空速率是硬上限</h3>
          </div>
        </div>
        <p>
          推荐架构把长文档限制在 {{ model.queue?.background_slots }} 个槽（超过
          {{ model.queue?.split_pages }} 页走异步队列），交互队列留
          {{ model.queue?.interactive_slots }} 个槽。长文档到达速率一旦超过下面的排空速率，
          队列会无限增长——那不是延迟变长，是永远排不完。
        </p>
        <div class="drain-grid">
          <div v-for="item in drainRates" :key="item.key">
            <span>{{ item.label }}</span>
            <strong>{{ fixed(item.perHour, 1) }}</strong>
            <small>份 / 小时 · {{ hoursPerDay }} 小时约 {{ number(item.perDay, 0) }} 份</small>
          </div>
        </div>
      </section>

      <section class="panel capacity-confidence">
        <div class="panel-heading">
          <div>
            <span class="section-kicker">HOW MUCH TO TRUST THIS</span>
            <h3>每一层的可信度不一样</h3>
          </div>
        </div>
        <ol class="confidence-list">
          <li v-for="item in model.confidence" :key="item.level">
            <span class="basis-tag" :class="`is-${item.level === '实测' ? 'measured' : 'estimated'}`">
              {{ item.level }}
            </span>
            <p>{{ item.text }}</p>
          </li>
        </ol>
        <p class="capacity-footnote">
          <AppIcon name="alert" :size="15" />
          整套数字都建立在 <code>hybrid-engine medium</code> 上，而该后端本轮没有与
          pipeline、vlm-engine、hybrid high 做过质量对比，「它是最合适的后端」本轮无法证明。
          长文档的并发放大是全模型里最弱的一环，建议保留至少 20% 余量。
        </p>
      </section>
    </template>
  </div>
</template>
