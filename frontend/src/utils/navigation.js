const menus = [
  { title: '运维首页', icon: 'Odometer', path: '/dashboard', perm: 'alert.view' },
  { title: '安全情报', icon: 'Lock', path: '/intel', perm: 'menu.intel' },
  {
    title: '告警中心', icon: 'Bell',
    children: [
      { title: '告警管理', icon: 'List', path: '/alerts', perm: 'alert.view' },
      { title: 'AI 分析报告', icon: 'Document', path: '/reports', perm: 'menu.reports' },
    ],
  },
  {
    title: '监控中心', icon: 'Monitor',
    children: [
      { title: '应用性能与服务拓扑', icon: 'Share', path: '/apm', perm: 'menu.apm' },
      { title: '虚拟化监控', icon: 'Cpu', path: '/vms', perm: 'menu.vms' },
    ],
  },
  {
    title: '资产中心', icon: 'Coin',
    children: [
      { title: '资产台账', icon: 'Files', path: '/assets', perm: 'asset.view' },
      { title: '资产拓扑', icon: 'Share', path: '/assets/topology', perm: 'asset.view' },
      { title: '机柜管理', icon: 'Grid', path: '/assets/dcim', perm: 'asset.view' },
      { title: 'IP 地址管理', icon: 'Connection', path: '/ipam', perm: 'asset.view' },
    ],
  },
  {
    title: '日志中心', icon: 'Notebook',
    children: [
      { title: '日志查询', icon: 'Tickets', path: '/logs', perm: 'log.view' },
      { title: '日志分析', icon: 'DataAnalysis', path: '/logs/analysis', perm: 'log.view' },
    ],
  },
  { title: '运维知识库', icon: 'Collection', path: '/kb', perm: 'kb.view' },
  { title: '报表中心', icon: 'DataAnalysis', path: '/report-output', perm: 'menu.output' },
  {
    title: '系统管理', icon: 'Setting',
    children: [
      { title: '系统配置', icon: 'Setting', path: '/settings/zabbix', perm: 'config.view' },
      { title: 'APM 监控对象', icon: 'Setting', path: '/apm/objects', perm: 'config.edit' },
      { title: 'AI 分析 Agent', icon: 'MagicStick', path: '/agents', perm: 'config.view' },
      { title: '用户与权限', icon: 'UserFilled', path: '/users', perm: 'user.manage' },
    ],
  },
]

export const screen = { title: '可视化大屏', path: '/screen', perm: 'alert.view' }

// 每组首页对应侧栏入口，组内页面沿用该入口的权限。
const sections = {
  '/dashboard': [
    { title: '运行总览', path: '/dashboard' },
    { title: '告警工作台', path: '/workbench' },
  ],
  '/assets': [
    { title: '资产列表', path: '/assets' },
    { title: '类型与属性', path: '/assets/types' },
    { title: '变更记录', path: '/assets/changes' },
  ],
  '/report-output': [
    { title: '报表输出', path: '/report-output' },
    { title: '服务器运行分析', path: '/report-output/runtime' },
  ],
}

const common = new Set(['/assets', '/assets/topology', '/assets/dcim', '/ipam', '/logs', '/logs/analysis', '/kb'])
export function navigationFor(has, settingsTabs, limited = false, isAdmin = true) {
  const allowed = item => common.has(item.path) || (has(item.perm) && (!limited || ['/resources','/intel','/apm','/reports','/vms','/report-output'].includes(item.path)))
  const entries = limited
    ? [{ title: '我的告警', icon: 'Bell', path: '/resources', perm: 'alert.view' }, ...menus]
    : menus
  const sidebar = entries.flatMap(item => {
    if (!item.children) return allowed(item) ? [item] : []
    const children = item.children.filter(allowed)
    return children.length ? [{ ...item, children }] : []
  })
  const pages = new Map()
  const shortcuts = []
  for (const group of sidebar) {
    for (const item of group.children || [group]) {
      if (item.path === '/settings/zabbix') {
        for (const tab of settingsTabs) {
          shortcuts.push({ path: '/settings/' + tab.path, label: '系统管理 / 系统配置 / ' + tab.title })
        }
        continue
      }
      const tabs = limited && item.path === '/report-output' ? null : sections[item.path]?.filter(tab => isAdmin || tab.path !== '/assets/types')
      if (tabs) {
        for (const tab of tabs) {
          pages.set(tab.path, { parent: item.path, title: item.title, tabs })
          shortcuts.push({ path: tab.path, label: item.title + ' / ' + tab.title })
        }
      } else {
        const label = group.children ? group.title + ' / ' + item.title : item.title
        shortcuts.push({ path: item.path, label })
      }
    }
  }
  const showScreen = allowed(screen)
  if (showScreen) shortcuts.push({ path: screen.path, label: screen.title })
  return { sidebar, shortcuts, pages, showScreen }
}
