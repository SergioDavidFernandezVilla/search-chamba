import {test} from 'node:test'
import assert from 'node:assert/strict'
import {adjusted,rate} from '../web/app/outcomes.ts'

const row=(track,priority,category='ready')=>({category,job:{
  status:'ready_for_review',ats:'demo',match_score:85,analysis:{decision:'clear',track,priority}
}})
const signals=[{key:'a',delta:-4},{key:'b',delta:5}]
test('Reordena las aptas sin modificar el origen ni otras posiciones',()=>{
 const rows=[row('a',85),row('a',84,'review'),row('b',81)]
 const before=JSON.stringify(rows)
 const items=adjusted(rows,signals,'track')
 assert.deepEqual(items.map(r=>r.priority),[86,84,81])
 assert.equal(JSON.stringify(rows),before)
 assert.deepEqual(adjusted(rows,[],'track').map(r=>r.change),[0,0,0])
})
test('Límites, bandas, portal y ausencia de señal',()=>{
 const rows=[row('b',99)]
 assert.equal(adjusted(rows,signals,'track')[0].priority,100)
 assert.equal(adjusted(rows,[{key:'85–100',delta:-1}],'band')[0].priority,98)
 assert.equal(adjusted(rows,[{key:'demo',delta:null}],'ats')[0].priority,99)
 assert.equal(rate(0,0),'—')
})

test('La estrategia se aplica antes del historial y solo en la cola de envío',()=>{
 const rows=[row('a',85),row('a',84,'review'),row('b',81)]
 rows[0].job.analysis.strategy={priority:70}
 rows[1].job.analysis.strategy={priority:99}
 rows[2].job.analysis.strategy={priority:89}
 assert.deepEqual(adjusted(rows,signals,'track',true).map(r=>r.priority),[94,84,66])
 assert.deepEqual(adjusted(rows,[],'track',false).map(r=>r.priority),[85,84,81])
})
