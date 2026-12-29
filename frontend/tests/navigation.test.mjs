import test from 'node:test'
import assert from 'node:assert/strict'
import { navigationFor } from '../src/utils/navigation.js'

const tabs = ['zabbix','llm','logs','vmware','notify','system','ad'].map(path => ({ path, title: path }))
test('sidebar, search and deep links', () => {
  const { sidebar, shortcuts, pages, showScreen } = navigationFor(() => true, tabs)
  assert.equal(sidebar.length, 8)
  assert.equal(sidebar.flatMap(i => i.children || [i]).length, 16)
  assert.equal(shortcuts.length, 27)
  assert.equal(new Set(shortcuts.map(i => i.path)).size, 27)
  assert.ok(!shortcuts.some(i => i.path.startsWith('/monitoring')))
  assert.equal(showScreen, true)
  assert.equal(pages.get('/assets/types').parent, '/assets')
  assert.equal(pages.get('/assets/changes').parent, '/assets')
  assert.equal(pages.get('/report-output/runtime').parent, '/report-output')
  assert.equal(pages.get('/workbench').parent, '/dashboard')
})
test('permission filtering also covers section links and screen', () => {
  for (const [perm, count] of [['alert.view', 4], ['report.view', 3], ['asset.view', 6], ['config.view', 8], ['none', 0]]) {
    const nav = navigationFor(p => p === perm, tabs)
    assert.equal(nav.shortcuts.length, count)
    assert.equal(nav.showScreen, perm === 'alert.view')
    assert.equal(nav.pages.has('/workbench'), perm === 'alert.view')
    assert.equal(nav.pages.has('/assets/types'), perm === 'asset.view')
    assert.equal(nav.pages.has('/report-output/runtime'), perm === 'report.view')
  }
})
