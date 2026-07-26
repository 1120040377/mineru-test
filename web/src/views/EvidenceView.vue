<script setup>
import { computed, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import StatusPill from '../components/StatusPill.vue'
import { benchData, number, secondsPerPage, shortId } from '../data/bench'

const mode = ref('conclusions')
const query = ref('')
const category = ref('all')
const selectedConclusionId = ref(benchData.conclusions[0]?.conclusion_id || '')
const selectedDocId = ref(benchData.docs[0]?.id || '')

function conclusionCategory(item) {
  const id = Number(String(item.conclusion_id || '').replace(/\D/g, ''))
  if (id >= 15) return 'quality'
  if (id === 9 || /失败|不兼容|事故/.test(item.claim || '')) return 'reliability'
  return 'performance'
}

function categoryLabel(value) {
  return { performance: '性能', quality: '质量', reliability: '可靠性' }[value] || '结论'
}

function categoryTone(value) {
  return { performance: 'info', quality: 'success', reliability: 'warning' }[value] || 'neutral'
}

const filteredConclusions = computed(() => {
  const needle = query.value.trim().toLowerCase()
  return benchData.conclusions.filter((item) => {
    const itemCategory = conclusionCategory(item)
    const matchesCategory = category.value === 'all' || itemCategory === category.value
    const matchesQuery =
      !needle ||
      [item.conclusion_id, item.claim, item.case_id, item.evidence_file, item.metric_name]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(needle))
    return matchesCategory && matchesQuery
  })
})

const selectedConclusion = computed(
  () =>
    benchData.conclusions.find((item) => item.conclusion_id === selectedConclusionId.value) ||
    filteredConclusions.value[0],
)
const selectedDoc = computed(
  () => benchData.docs.find((item) => item.id === selectedDocId.value) || benchData.docs[0],
)

function selectConclusion(id) {
  selectedConclusionId.value = id
}
</script>

<template>
  <div class="page-content evidence-page">
    <section class="page-lead compact">
      <div>
        <span class="section-kicker">TRACEABLE EVIDENCE</span>
        <h2>结论不是终点，它只是证据链的入口。</h2>
        <p>每条结论保留指标值、适用子集、证据文件、筛选条件和必要注释。</p>
      </div>
      <div class="evidence-counts">
        <div><strong>{{ benchData.conclusions.length }}</strong><span>结论</span></div>
        <div><strong>{{ benchData.docs.length }}</strong><span>文档</span></div>
      </div>
    </section>

    <nav class="mode-switch" aria-label="证据内容类型">
      <button :class="{ active: mode === 'conclusions' }" @click="mode = 'conclusions'">
        结论索引
      </button>
      <button :class="{ active: mode === 'documents' }" @click="mode = 'documents'">
        完整报告与说明
      </button>
    </nav>

    <template v-if="mode === 'conclusions'">
      <section class="evidence-toolbar">
        <label class="search-field">
          <AppIcon name="search" :size="18" />
          <input v-model="query" type="search" placeholder="搜索结论、用例或证据文件" />
        </label>
        <div class="segmented-filter">
          <button :class="{ active: category === 'all' }" @click="category = 'all'">全部</button>
          <button :class="{ active: category === 'performance' }" @click="category = 'performance'">性能</button>
          <button :class="{ active: category === 'quality' }" @click="category = 'quality'">质量</button>
          <button :class="{ active: category === 'reliability' }" @click="category = 'reliability'">可靠性</button>
        </div>
      </section>

      <div class="evidence-layout">
        <section class="conclusion-list">
          <button
            v-for="item in filteredConclusions"
            :key="item.conclusion_id"
            :class="{ active: selectedConclusion?.conclusion_id === item.conclusion_id }"
            @click="selectConclusion(item.conclusion_id)"
          >
            <div class="conclusion-meta">
              <span>{{ item.conclusion_id }}</span>
              <StatusPill
                :tone="categoryTone(conclusionCategory(item))"
                :label="categoryLabel(conclusionCategory(item))"
              />
            </div>
            <p>{{ item.claim }}</p>
            <div class="conclusion-value">
              <strong>{{ number(item.metric_value, 4) }}</strong>
              <span>{{ item.unit }}</span>
              <small>{{ item.subset }}</small>
            </div>
          </button>
          <div v-if="!filteredConclusions.length" class="empty-state">
            <AppIcon name="search" :size="26" />
            <h3>没有匹配结论</h3>
            <p>试试更短的关键词。</p>
          </div>
        </section>

        <aside v-if="selectedConclusion" class="evidence-detail">
          <div class="evidence-detail-head">
            <span>{{ selectedConclusion.conclusion_id }}</span>
            <StatusPill
              :tone="categoryTone(conclusionCategory(selectedConclusion))"
              :label="categoryLabel(conclusionCategory(selectedConclusion))"
            />
          </div>
          <h3>{{ selectedConclusion.claim }}</h3>
          <div class="evidence-primary-value">
            <strong>{{ number(selectedConclusion.metric_value, 4) }}</strong>
            <span>{{ selectedConclusion.unit }}</span>
            <span v-if="selectedConclusion.unit === 'pages/s'" class="reciprocal-value">
              ≈ {{ secondsPerPage(selectedConclusion.metric_value) }} s/page
            </span>
            <small>{{ selectedConclusion.metric_name }}</small>
          </div>
          <dl>
            <div>
              <dt>主用例</dt>
              <dd>
                <RouterLink
                  v-if="selectedConclusion.case_id"
                  :to="`/runs/${encodeURIComponent(selectedConclusion.case_id)}`"
                >
                  {{ shortId(selectedConclusion.case_id, 42) }}
                </RouterLink>
                <template v-else>—</template>
              </dd>
            </div>
            <div>
              <dt>对比用例</dt>
              <dd>{{ selectedConclusion.comparison_case_id || '—' }}</dd>
            </div>
            <div>
              <dt>数据子集</dt>
              <dd>{{ selectedConclusion.subset }}</dd>
            </div>
            <div>
              <dt>证据文件</dt>
              <dd><code>{{ selectedConclusion.evidence_file }}</code></dd>
            </div>
            <div>
              <dt>取值位置 / 过滤条件</dt>
              <dd><code>{{ selectedConclusion.evidence_filter }}</code></dd>
            </div>
            <div>
              <dt>Manifest SHA256</dt>
              <dd><code>{{ selectedConclusion.manifest_sha256 }}</code></dd>
            </div>
          </dl>
          <div v-if="selectedConclusion.notes" class="evidence-note">
            <AppIcon name="info" :size="18" />
            <p>{{ selectedConclusion.notes }}</p>
          </div>
        </aside>
      </div>
    </template>

    <div v-else class="documents-layout">
      <aside class="document-index">
        <span class="index-label">文档目录</span>
        <button
          v-for="doc in benchData.docs"
          :key="doc.id"
          :class="{ active: selectedDoc?.id === doc.id }"
          @click="selectedDocId = doc.id"
        >
          <strong>{{ doc.title }}</strong>
          <small>{{ doc.path }}</small>
        </button>
      </aside>
      <section v-if="selectedDoc" class="document-reader">
        <header>
          <div>
            <span>{{ selectedDoc.path }}</span>
            <h3>{{ selectedDoc.title }}</h3>
          </div>
          <span class="plain-badge">READ ONLY</span>
        </header>
        <article class="markdown-body" v-html="selectedDoc.html"></article>
      </section>
    </div>
  </div>
</template>
