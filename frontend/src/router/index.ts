import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import MedicalTransfer from '@/views/MedicalTransfer.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/medical-transfer', name: 'medical-transfer', component: MedicalTransfer },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
