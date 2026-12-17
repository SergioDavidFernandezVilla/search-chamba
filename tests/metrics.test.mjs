import {test} from 'node:test'
import assert from 'node:assert/strict'
import {summarize} from '../web/app/metrics.ts'

test('Cada candidatura cuenta una vez por hito, incluso tras el rechazo',()=>{
  const row=(...stages)=>({
    submitted_at:'2026-01-01T00:00:00Z',
    events:stages.map((stage,i)=>({stage,recorded_at:'2026-01-0'+(i+2)+'T00:00:00Z'})).reverse()
  })
  const s=summarize([row('screen','technical','rejected'),row('silent'),row('offer','hired'),row()])
  assert.equal(s.total,4)
  assert.equal(s.positive,2)
  assert.equal(s.rejected,1)
  assert.equal(s.interviews,1)
  assert.equal(s.rate(s.interviews),'25%')
  assert.equal(s.replies,2)
  assert.equal(s.delay,'1.0 días')
  assert.equal(s.offers,1)
  assert.equal(s.hires,1)
  assert.equal(summarize([]).rate(0),'—')
})
