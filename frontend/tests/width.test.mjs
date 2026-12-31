import test from 'node:test'
import assert from 'node:assert/strict'
import {initialModel} from '../src/views/assets/assetMenu.js'
import {bounded,limits} from '../src/utils/panelWidth.js'
test('台账以授权分组顺序进入单一模型，优先使用有效跳转',()=>{
  const rows=[{id:1,code:'db',name:'数据库'},{id:2,code:'host',name:'主机'}]
  const meta={groups:[{id:2,name:'计算机'}],membership:{2:2}}
  assert.equal(initialModel(rows,meta),'host')
  assert.equal(initialModel(rows,meta,'db'),'db')
  assert.equal(initialModel(rows,meta,'unknown'),'host')
  assert.equal(initialModel([],meta,'db'),'')
})
test('菜单和详情宽度根据窗口限制并支持重置',()=>{
  const s=limits('sidebar',1440),d=limits('detail',1440)
  assert.deepEqual([0,1,350,999].map(v=>bounded(v,s)),[230,190,350,420])
  assert.deepEqual([NaN,10,1100,2000].map(v=>bounded(v,d)),[930,560,1100,1382])
  assert.equal(bounded(930,limits('detail',375)),360)
})
