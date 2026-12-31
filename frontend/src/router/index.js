import { createRouter, createWebHashHistory } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '../stores/auth'

import { navigationFor } from '../utils/navigation'

const routes = [
  { path: '/login', name: 'login', component: () => import('../views/LoginView.vue'), meta: { public: true } },
  // 监控大屏：全屏独立路由，不使用主布局（无侧边栏）
  { path: '/screen', name: 'screen', component: () => import('../views/ScreenView.vue'), meta: { title: '可视化大屏' } },
  {
    path: '/',
    component: () => import('../layouts/MainLayout.vue'),
    redirect: '/dashboard',
    children: [
      { path: 'resources', name: 'resources', component: () => import('../views/ResourceDesk.vue'), meta: { title: '我的告警', perm: 'alert.view' } },
      { path: 'dashboard', name: 'dashboard', component: () => import('../views/DashboardView.vue'), meta: { title: '运维首页', icon: 'Odometer' } },
      { path: 'intel', name: 'intel', component: () => import('../views/IntelView.vue'), meta: { perm: 'menu.intel', title: '安全情报', icon: 'Lock' } },
      { path: 'workbench', name: 'workbench', component: () => import('../views/WorkbenchView.vue'), meta: { title: '告警工作台', icon: 'Platform' } },
      {
        path: 'alerts',
        name: 'alerts',
        component: () => import('../views/alerts/AlertListView.vue'),
        meta: { title: '告警管理', group: '告警中心', icon: 'Bell' },
      },
      {
        path: 'alerts/resolved',
        name: 'alerts-resolved',
        component: () => import('../views/alerts/AlertListView.vue'),
        meta: { title: '已恢复告警', group: '告警中心', icon: 'CircleCheck' },
      },
      {
        path: 'alerts/:id',
        name: 'alert-detail',
        component: () => import('../views/alerts/AlertDetailView.vue'),
        meta: { title: '告警分析工作台', group: '告警中心', icon: 'Bell', hidden: true },
      },
      {
        path: 'reports',
        name: 'reports',
        component: () => import('../views/reports/ReportListView.vue'),
        meta: { perm: 'menu.reports', title: 'AI 分析报告', group: '告警中心', icon: 'Document' },
      },
      {
        path: 'kb',
        name: 'kb',
        component: () => import('../views/kb/KnowledgeBaseView.vue'),
        meta: { title: '运维知识库', icon: 'Collection' },
      },
      {
        path: 'reports/:id',
        name: 'report-detail',
        component: () => import('../views/reports/ReportDetailView.vue'),
        meta: { perm: 'menu.reports', title: '报告详情', group: '告警中心', icon: 'Document', hidden: true },
      },
      { path: 'monitoring', name: 'monitoring', component: () => import('../views/monitoring/MonitoringView.vue'), meta: { title: '监控项查询', icon: 'Monitor' } },
      { path: 'monitoring/runtime', redirect: '/report-output/runtime' },
      { path: 'monitoring/hosts', name: 'monitoring-hosts', component: () => import('../views/monitoring/HostsView.vue'), meta: { title: '主机监控', icon: 'Monitor' } },
      { path: 'monitoring/problems', name: 'monitoring-problems', component: () => import('../views/monitoring/ProblemsView.vue'), meta: { title: 'Zabbix 未恢复问题', icon: 'Warning' } },
      { path: 'vms', name: 'vms', component: () => import('../views/virtualization/VMsView.vue'), meta: { perm: 'menu.vms', title: '虚拟化监控', icon: 'Cpu' } },
      { path: 'assets', name: 'assets', component: () => import('../views/assets/AssetListView.vue'), meta: { title: '资产台账', icon: 'Coin' } },
      { path: 'assets/types', name: 'assets-types', component: () => import('../views/assets/AssetTypeView.vue'), meta: { title: '类型与属性', icon: 'Grid' } },
      { path: 'assets/dcim', name: 'dcim', component: () => import('../views/assets/DcimView.vue'), meta: { title: '机柜管理', icon: 'Grid' } },
      { path: 'assets/topology', name: 'assets-topology', component: () => import('../views/assets/AssetTopologyView.vue'), meta: { title: '资产拓扑', icon: 'Share' } },
      { path: 'assets/changes', name: 'assets-changes', component: () => import('../views/assets/AssetChangeView.vue'), meta: { title: '变更记录', icon: 'Tickets' } },
      { path: 'cmdb', redirect: '/assets' },
      { path: 'logs', name: 'logs', component: () => import('../views/logs/LogQueryView.vue'), meta: { title: '日志查询', icon: 'Tickets' } },
      { path:'apm/objects',name:'apm-objects',component:()=>import('../views/ApmObjects.vue'),meta:{title:'APM 监控对象',perm:'config.edit'} },
      { path: 'apm', name: 'apm', component: () => import('../views/ApmView.vue'), meta: { perm: 'menu.apm', title: '应用性能与服务拓扑', icon: 'Share' } },
      { path: 'logs/analysis', name: 'log-analysis', component: () => import('../views/logs/LogAnalysisView.vue'), meta: { title: '日志分析', icon: 'DataAnalysis' } },
      { path: 'report-output', name: 'report-output', component: () => import('../views/ReportOutputView.vue'), meta: { perm: 'menu.output', title: '报表输出', icon: 'Printer' } },
      { path: 'report-output/runtime', name: 'report-runtime', component: () => import('../views/monitoring/RuntimeView.vue'), meta: { perm: 'menu.output', title: '服务器运行分析', icon: 'TrendCharts' } },
      { path: 'ipam', name: 'ipam', component: () => import('../views/ipam/IPAMView.vue'), meta: { title: 'IP 地址管理', icon: 'Connection' } },
      { path: 'toolbox', redirect: '/ipam' },
      { path: 'toolbox/scan', redirect: '/ipam' },
      { path: 'agents', name: 'agents', component: () => import('../views/settings/AgentsView.vue'), meta: { perm: 'config.view', title: 'AI 分析 Agent', icon: 'MagicStick' } },
      {
        path: 'users',
        name: 'users',
        component: () => import('../views/UsersView.vue'),
        meta: { title: '用户与权限', icon: 'UserFilled', perm: 'user.manage' },
      },
      // 兼容旧入口：设置页内的用户管理已独立为一级菜单
      { path: 'settings/users', redirect: '/users' },
      {
        path: 'settings/:tab?',
        name: 'settings',
        component: () => import('../views/settings/SettingsView.vue'),
        meta: { perm: 'config.view',
          title: '系统配置', icon: 'Setting',
          children: [
            { path: 'zabbix', title: 'Zabbix' },
            { path: 'llm', title: '大模型' },
            { path: 'logs', title: '日志平台' },
            { path: 'vmware', title: 'VMware vCenter' },
            { path: 'notify', title: '通知渠道' },
            { path: 'system', title: '分析参数' },
            { path: 'ad', title: 'AD 域认证' },
          ],
        },
      },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
]

const router = createRouter({
  history: createWebHashHistory(),
  routes,
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  // token 由 httpOnly Cookie 管理，前端用 username 作为已登录的快速判断
  // （真正的鉴权由后端 Cookie 校验，401 时响应拦截器会跳转登录）
  if (!to.meta.public && !auth.username) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (to.name === 'login' && auth.username) {
    return { name: 'dashboard' }
  }
  // 刷新页面后角色/权限只在内存中，需要重新拉取（菜单与按钮按权限渲染）
  if (auth.username && !auth.permissionsLoaded) {
    try {
      await auth.fetchProfile()
    } catch (e) {
      await auth.logout()
      return { name: 'login', query: { redirect: to.fullPath } }
    }
  }
  // 页面级权限拦截（例如普通用户直接输入 /users）
  if (to.name === 'assets-types' && !auth.isAdmin) return '/assets'
  if (auth.limited) {
    const paths = navigationFor(p => auth.has(p), [], true, auth.isAdmin).shortcuts
    if (!paths.some(item => item.path === to.path)) return { path: paths[0].path }
  } else if (to.name === 'resources' || (to.name === 'dashboard' && !auth.has('alert.view'))) {
    return { path: auth.has('alert.view') ? '/dashboard' : '/assets' }
  }
  if (to.meta.perm && !auth.has(to.meta.perm)) {
    ElMessage.warning('当前账号无权访问该页面')
    return { name: 'dashboard' }
  }
  return true
})

export default router
