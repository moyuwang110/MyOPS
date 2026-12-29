import test from 'node:test'
import assert from 'node:assert/strict'
import {groupImpact} from '../src/utils/impact.js'
import {state, serviceCards} from '../src/utils/apmHealth.js'
test('按对象编号隔离同名服务，优先展示有失败的服务',()=>{
  const rows=[{source:'one',name:'a',errors:0},{source:'two',name:'a',errors:1},{source:'two',name:'a',errors:2}]
  const groups=groupImpact(rows)
  assert.deepEqual(groups.map(x=>x.id),['two','one'])
  assert.equal(groups[0].errors,3)
  assert.equal(rows[0].source,'one')
  assert.deepEqual(groupImpact([]),[])
})
test('无样本与阈值边界',()=>{
  assert.equal(state({}),'暂无数据')
  assert.equal(state({n:9,errors:1}),'样本不足')
  assert.equal(state({n:100,errors:1}),'警告')
  assert.equal(state({n:100,errors:5}),'严重')
  assert.equal(state({n:40,p95:500}),'警告')
  assert.equal(state({n:40,p95:2000}),'严重')
})
test('区分入口和依赖，保留空对象',()=>{
 const cards=serviceCards([{nodes:[]},{nodes:[{kind:'db'},{kind:'server',n:5}]}])
 assert.equal(cards[1].main.n,5)
 assert.equal(cards[1].children.length,1)
 assert.deepEqual(cards[0].main,{})
})
