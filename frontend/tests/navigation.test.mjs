import test from 'node:test'
import assert from 'node:assert/strict'
import { navigationFor } from '../src/utils/navigation.js'

const tabs = ['zabbix','llm','logs','vmware','notify','system','ad'].map(path => ({ path, title: path }))
test('sidebar, search and deep links', () => {
  const { sidebar, shortcuts, pages, showScreen } = navigationFor(() => true, tabs)
  assert.equal(sidebar.length, 9)
  assert.equal(sidebar.flatMap(i => i.children || [i]).length, 18)
  assert.equal(shortcuts.length, 29)
  assert.equal(new Set(shortcuts.map(i => i.path)).size, 29)
  assert.ok(!shortcuts.some(i => i.path.startsWith('/monitoring')))
  assert.equal(showScreen, true)
  assert.equal(pages.get('/assets/types').parent, '/assets')
  assert.equal(pages.get('/assets/changes').parent, '/assets')
  assert.equal(pages.get('/report-output/runtime').parent, '/report-output')
  assert.equal(pages.get('/workbench').parent, '/dashboard')
})
test('permission filtering also covers section links and screen', () => {
  for (const [perm, count] of [['alert.view', 14], ['report.view', 12], ['asset.view', 10], ['config.view', 17], ['none', 9]]) {
    const nav = navigationFor(p => p === perm, tabs)
    assert.equal(nav.shortcuts.length, count)
    assert.equal(nav.showScreen, perm === 'alert.view')
    assert.equal(nav.pages.has('/workbench'), perm === 'alert.view')
    assert.equal(nav.pages.has('/assets/types'), true)
    assert.equal(nav.pages.has('/report-output/runtime'), perm === 'report.view')
  }
})

test('scoped navigation keeps shared pages without exposing global alerts', () => {
  for (const canAlert of [false, true]) {
    const nav = navigationFor(p => p !== 'alert.view' || canAlert, tabs, true)
    const paths = nav.shortcuts.map(i => i.path)
    for (const path of ['/assets','/assets/topology','/assets/dcim','/ipam','/logs','/logs/analysis','/kb']) assert.ok(paths.includes(path))
    assert.equal(paths.includes('/resources'), canAlert)
    assert.equal(paths.includes('/intel'), canAlert)
    assert.equal(nav.showScreen, false)
    assert.ok(!paths.some(p => ['/alerts','/dashboard','/users','/apm'].includes(p)))
  }
})
