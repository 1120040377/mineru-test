<script setup>
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import AppIcon from './components/AppIcon.vue'
import { benchData, dateTime } from './data/bench'

const route = useRoute()
const navOpen = ref(false)

const navigation = [
  { to: '/', label: '总览', icon: 'overview' },
  { to: '/runs', label: '实验用例', icon: 'runs' },
  { to: '/comparisons', label: '对比分析', icon: 'compare' },
  { to: '/capacity', label: '容量规划', icon: 'server' },
  { to: '/evidence', label: '结论与报告', icon: 'evidence' },
]

const routeTitle = computed(() => route.meta.title || '测评结果')
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar" :class="{ 'is-open': navOpen }">
      <div class="brand">
        <div class="brand-mark" aria-hidden="true">
          <span>M</span>
        </div>
        <div>
          <strong>MinerU Bench</strong>
          <small>Evaluation desk</small>
        </div>
      </div>

      <nav class="primary-nav" aria-label="主导航">
        <RouterLink
          v-for="item in navigation"
          :key="item.to"
          :to="item.to"
          class="nav-item"
          @click="navOpen = false"
        >
          <AppIcon :name="item.icon" :size="18" />
          <span>{{ item.label }}</span>
        </RouterLink>
      </nav>

      <div class="sidebar-note">
        <span class="pulse-dot" aria-hidden="true"></span>
        <div>
          <b>{{ benchData.runs.length }} 个实测用例</b>
          <small>数据来自本地结果目录</small>
        </div>
      </div>

      <div class="sidebar-footer">
        <span>DATA SNAPSHOT</span>
        <time>{{ dateTime(benchData.generated_utc) }}</time>
      </div>
    </aside>

    <div v-if="navOpen" class="nav-scrim" @click="navOpen = false"></div>

    <main class="workspace">
      <header class="topbar">
        <div class="topbar-title">
          <button class="icon-button mobile-menu" aria-label="打开导航" @click="navOpen = true">
            <AppIcon name="menu" />
          </button>
          <div>
            <span class="eyebrow">MINERU / EVALUATION</span>
            <h1>{{ routeTitle }}</h1>
          </div>
        </div>
        <div class="topbar-meta">
          <span class="source-state"><i></i>本地快照</span>
          <span>{{ benchData.workspace }}</span>
        </div>
      </header>

      <RouterView />
    </main>
  </div>
</template>
