import test from 'node:test'
import assert from 'node:assert/strict'
import { filterModels } from '../src/views/assets/modelFilter.js'

test('模型名称、编码、空结果、清空与原始对象保留', () => {
  const active = { name: '数据库', code: 'DB' }
  const models = Object.freeze([active, { name: '主机', code: 'host' }])
  assert.equal(filterModels(models, '数据')[0], active)
  assert.equal(filterModels(models, ' db ')[0], active)
  assert.deepEqual(filterModels(models, 'xyz'), [])
  assert.equal(filterModels(models, ''), models)
  assert.equal(models[0], active)
})
