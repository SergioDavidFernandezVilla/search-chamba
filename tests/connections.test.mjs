import {test} from 'node:test'
import assert from 'node:assert/strict'
import {draft,channels} from '../web/app/connections.ts'
const contact={alias:'Test',company:'Demo',next_action:'EXCLUDE',role:'EXCLUDE'}
test('Borrador en español usa el puesto y solo el contexto elegido',()=>{
 const text=draft(contact,{title:'Backend Developer',company:'Demo'},'referral',false,'Mi proyecto')
 assert.match(text,/Backend Developer en Demo/)
 assert.match(text,/Mi proyecto/)
 assert.doesNotMatch(text,/EXCLUDE/)
})
test('La presentación en inglés también funciona sin vacante',()=>{
 assert.match(draft(contact,undefined,'intro',true,''),/Hi Test,.*Demo/)
 assert.notEqual(channels.unknown,channels.direct)
})

test('Usa la especialidad de la vacante solo en presentaciones y referencias',()=>{
 const position={pitch_es:'Enfoque de IA',pitch_en:'AI focus'}
 const role={title:'Engineer',company:'Demo',analysis:{cv_report:{positioning:position}}}
 assert.match(draft(contact,role,'intro',false,''),/Enfoque de IA/)
 assert.match(draft(contact,role,'referral',true,''),/AI focus/)
 assert.doesNotMatch(draft(contact,role,'thanks',true,''),/AI focus/)
 assert.doesNotMatch(draft(contact,role,'intro',true,'Personal'),/AI focus/)
})
