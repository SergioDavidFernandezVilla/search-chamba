import test from 'node:test'
import assert from 'node:assert/strict'
import { request, ApiError } from '../web/app/api.ts'

test('Errores HTTP sin filtrar HTML ni ocultar el estado', async t => {
  for (const [status, body, expected] of [[502, '<html>private</html>', /502/], [500, '', /500/], [409, '{"detail":"Cambió el CV"}', /Cambió el CV/]]) {
    t.mock.method(globalThis,'fetch', async () => new Response(body,{status}))
    await assert.rejects(request('/jobs'), error => error instanceof ApiError &&
      error.status===status && expected.test(error.message) && !error.message.includes('private'))
    t.mock.restoreAll()
  }
})
test('Respuesta vacía y envío de escrituras locales', async t => {
  t.mock.method(globalThis,'fetch',async (_,options)=>{
    assert.equal(options.headers['X-Chamba'],'1')
    return new Response(null,{status:204})
  })
  assert.equal(await request('/jobs/1','PUT',{}),undefined)
})
test('Error de conexión explicado',async t=>{
  t.mock.method(globalThis,'fetch',async ()=>{throw new TypeError('network')})
  await assert.rejects(request('/jobs'), /API local/)
})

test('Solo el aviso semántico estructurado permite confirmar un override', async t => {
  for (const code of ['semantic_mismatch', 'invalid_evidence']) {
    t.mock.method(globalThis, 'fetch', async () => new Response(
      JSON.stringify({detail: {code, message: 'Aviso del backend'}}), {status: 422}
    ))
    await assert.rejects(request('/jobs/1/review', 'POST', {}), error =>
      error instanceof ApiError && error.code === code && error.message === 'Aviso del backend')
    t.mock.restoreAll()
  }
})
