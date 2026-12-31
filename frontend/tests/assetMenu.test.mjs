import test from 'node:test'
import assert from 'node:assert/strict'
import {buildGroups} from '../src/views/assets/assetMenu.js'
test('资产菜单仅列出可见模型，支持分组别名和编码搜索', () => {
  const meta={groups:[{id:2,name:'数据库'},{id:1,name:'计算机'}],membership:{3:1,4:2}}
  const types=[{id:3,name:'物理机',code:'ve_host'},{id:5,name:'其它',code:'other'}]
  assert.deepEqual(buildGroups(types,meta).map(g=>g.name),['服务器','未分组'])
  for(const key of ['服务',' HOST ','物理']) assert.deepEqual(buildGroups(types,meta,key)[0].models,[types[0]])
  assert.deepEqual(buildGroups([],meta),[])
  assert.deepEqual(buildGroups(types,meta,'数据库'),[])
})
