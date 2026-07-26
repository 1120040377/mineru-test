import { createRouter, createWebHashHistory } from 'vue-router'
import OverviewView from './views/OverviewView.vue'
import RunsView from './views/RunsView.vue'
import RunDetailView from './views/RunDetailView.vue'
import ComparisonsView from './views/ComparisonsView.vue'
import CapacityView from './views/CapacityView.vue'
import EvidenceView from './views/EvidenceView.vue'

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/', name: 'overview', component: OverviewView, meta: { title: '总览' } },
    { path: '/runs', name: 'runs', component: RunsView, meta: { title: '实验用例' } },
    {
      path: '/runs/:caseId',
      name: 'run-detail',
      component: RunDetailView,
      meta: { title: '用例详情' },
    },
    {
      path: '/comparisons',
      name: 'comparisons',
      component: ComparisonsView,
      meta: { title: '对比分析' },
    },
    {
      path: '/capacity',
      name: 'capacity',
      component: CapacityView,
      meta: { title: '容量规划' },
    },
    { path: '/evidence', name: 'evidence', component: EvidenceView, meta: { title: '结论与报告' } },
  ],
  scrollBehavior: () => ({ top: 0 }),
})

router.afterEach((to) => {
  document.title = `${to.meta.title || '测评结果'} · MinerU Bench`
})

export default router
