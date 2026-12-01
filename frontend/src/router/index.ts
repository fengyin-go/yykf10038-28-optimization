import { createRouter, createWebHistory } from 'vue-router'

import CrossDashboard from '@/views/CrossDashboard.vue'
import ForensicsView from '@/views/ForensicsView.vue'
import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/cross', name: 'cross-dashboard', component: CrossDashboard },
    { path: '/illegal_clue/forensics', name: 'forensics', component: ForensicsView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router