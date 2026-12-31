import test from 'node:test'
import assert from 'node:assert/strict'
import {diffRows} from '../src/views/assets/changeDiff.js'

test('审计只展示变化字段并保留零和布尔值',()=>{
  const old_value = JSON.stringify({name:'A',attributes:{n:0,enabled:false}})
  const new_value = JSON.stringify({name:'A',attributes:{n:1,enabled:true}})
  assert.deepEqual(diffRows({old_value,new_value}),[
    {field:'属性 · n',before:'0',after:'1'},
    {field:'属性 · enabled',before:'false',after:'true'}
  ])
})
test('兼容既有纯文本记录',()=>{
  assert.deepEqual(diffRows({field:'owner',old_value:'甲',new_value:'乙'}),
    [{field:'owner',before:'甲',after:'乙'}])
})
