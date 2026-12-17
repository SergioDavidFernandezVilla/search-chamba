import {MailPanel,CompareCV} from './Followup'
import {Original} from './LocalReview'
import Conversions from './Conversions'
import {Channel} from './Channel'
import {channels,referrals,type Link} from './connections'
import Interview from './Interview'
import {useEffect,useState} from 'react'
import {Application,closed,stageOf,stages,summarize} from './metrics'

type RequestFn=(path:string, method?:string, data?:unknown)=>Promise<any>
const when=(date:string)=>new Date(date).toLocaleString('es-MX',{dateStyle:'medium',timeStyle:'short'})
const day=(d:Date)=>new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,10)

function Stats({rows,tracks}:{rows:Application[],tracks:Record<string,string>}){
 const [source,group]=useState('0')
 const s=summarize(rows)
 const groups=new Map<string,Application[]>()
 for(const row of rows){
   const key=source==='2'?channels[row.channel||'unknown']:source==='1'?row.ats:tracks[row.track||'']||'Sin clasificar'
   if(!groups.has(key)) groups.set(key,[])
   groups.get(key)!.push(row)
 }
 return <section className="stats">
   <div className="numbers">
   {[['Enviadas',s.total,'Total'],['Respuestas',s.replies,s.rate(s.replies)],['Entrevistas',s.interviews,s.rate(s.interviews)],['Ofertas',s.offers,s.rate(s.offers)],['Contrataciones',s.hires,s.rate(s.hires)]].map(([label,n,p])=>
     <div key={label}>{label}<strong>{n}</strong><small>{p}</small></div>)}
   </div>
   <p>Primera respuesta registrada en promedio · {s.delay}</p>
   <details><summary>Comparar resultados y ver cómo se calculan</summary>
    <p>Interés positivo · {s.positive} ({s.rate(s.positive)}) · Rechazos actuales · {s.rejected} ({s.rate(s.rejected)}) · Sin respuesta registrada · {s.total-s.replies}</p>
    <select aria-label="Agrupar por" value={source} onChange={e=>group(e.target.value)}>
      <option value="0">Por especialidad</option><option value="1">Por portal</option><option value="2">Por canal de contratación</option>
    </select>
    <div className="overflow-x-auto"><table><thead><tr><th>{source==='2'?'Canal':source==='1'?'Portal':'Especialidad'}</th><th>Enviadas</th><th>Respuestas</th><th>Entrevistas</th><th>Conversión a entrevista</th><th>Ofertas</th><th>Conversión a oferta</th><th>Referencias confirmadas</th></tr></thead>
    <tbody>{Array.from(groups,([key,items])=>{
      const g=summarize(items)
      return <tr key={key}><th>{key}</th><td>{g.total}</td><td>{g.replies}</td><td>{g.interviews}</td><td>{g.rate(g.interviews)}</td><td>{g.offers}</td><td>{g.rate(g.offers)}</td><td>{items.filter(item=>item.referral==='confirmed').length}</td></tr>
    })}</tbody></table></div>
    <p>Cada porcentaje usa los envíos del periodo. Cada candidatura cuenta una vez por hito. La primera respuesta incluye rechazos, entrevistas y ofertas. Solo cuentan entrevistas registradas. Una contratación implica oferta. Los tiempos usan la fecha de registro.</p>
   </details>
 </section>
}

function Editor({a,save,busy,request,attributed}:{attributed:(v:Link)=>void,request:RequestFn,a:Application,save:(event:unknown)=>void,busy:boolean}){
 const latest=a.events[0]
 const [stage,set]=useState(stageOf(a))
 const ended=closed.includes(stage)
 return <section className="editor">
  <p>{a.company} · {a.ats}</p><h2>{a.title}</h2>
  {a.cv_version&&<p>Versión del PDF generado · {a.cv_version}</p>}
  {a.selection&&<small>Selección de logros del CV · {a.selection}</small>}
  {a.archived?<Original id={a.id} request={request}/>:<small>Envío anterior sin copia histórica.</small>}
  <p>{channels[a.channel||'unknown']} · {referrals[a.referral||'none']}</p>
  <Channel id={a.id} request={request} saved={attributed}/>
  <Interview a={a} request={request}/>
  <form onSubmit={e=>{
    e.preventDefault()
    save({stage,revision:latest?.id||0, due:null,...Object.fromEntries(
      Array.from(new FormData(e.currentTarget)).filter(([,v])=>v!==''))})
  }}>
   <label>Etapa<select value={stage} onChange={e=>set(e.target.value)}>{Object.entries(stages).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
   {stage==='rejected'&&<label>Motivo del rechazo<input name="reason" maxLength={500} defaultValue={latest?.reason}/></label>}
   <label>Nota para el historial<textarea name="note" maxLength={5000} placeholder="Acuerdos, comentarios o preguntas de entrevista"/></label>
   {!ended&&<><label>Próxima acción<input name="next_action" maxLength={300} defaultValue={latest?.next_action} placeholder="Borra el texto y la fecha para completarla"/></label>
   <label>Fecha pendiente<input name="due" type="date" defaultValue={latest?.due||''}/></label></>}
   <button className="primary" disabled={busy}>Guardar actualización</button>
  </form>
  <h3>Historial</h3>
  {a.events.map(e=><article key={e.id}><strong>{stages[e.stage]}</strong> · {when(e.recorded_at)}
   {e.reason&&<p>Motivo · {e.reason}</p>}<p className="whitespace-pre-wrap">{e.note}</p>
   {e.next_action&&<p>{e.due} {e.next_action}</p>}</article>)}
  <article><strong>Enviada</strong> · {when(a.submitted_at)}<p>{a.notes}</p></article>
 </section>
}

export default function Tracking({request,tracks,initial}:{request:RequestFn,tracks:Record<string,string>,initial?:number}){
 const [data,load]=useState<Application[]>(),[selected,pick]=useState(initial)
 const [query,search]=useState(''),[stage,filter]=useState(''),[period,limit]=useState('')
 const [busy,lock]=useState(false),[error,fail]=useState(''),[message,show]=useState('')
 useEffect(()=>{request('/applications').then(load).catch(e=>fail(e.message))},[request])
 const today=day(new Date())
 const cutoff=new Date()
 cutoff.setDate(cutoff.getDate()-Number(period)+1)
 cutoff.setHours(0,0,0,0)
 const cohort=(data||[]).filter(a=>!period||day(new Date(a.submitted_at))>=day(cutoff))
 const due=(a:Application)=>a.events[0]?.due||'9999-12-31'
 const rows=cohort.filter(a=>(!stage||(stage==='due'?due(a)<=today:stageOf(a)===stage))&&
   (a.company+' '+a.title).toLowerCase().includes(query.trim().toLowerCase())).sort((a,b)=>due(a).localeCompare(due(b)))
 const active=rows.find(a=>a.id===selected)||rows[0]
 async function save(event:unknown){
   lock(true);fail('');show('')
   try{
     await request('/applications/'+active.id+'/events','POST',event)
     show('Actualización guardada en '+active.company)
     pick(active.id);filter('')
     load(await request('/applications'))
   }catch(e){fail(e instanceof Error?e.message:'Error al guardar')}finally{lock(false)}
 }
 return <div className="tracking">
  <div className="flex flex-wrap justify-between gap-3"><h1>Seguimiento</h1>
  <select aria-label="Periodo de envío" value={period} onChange={e=>limit(e.target.value)}><option value="">Todos los envíos</option><option value="30">Últimos 30 días</option><option value="90">Últimos 90 días</option></select></div>
  {error&&<p role="alert" className="warn">{error}</p>}
  {message&&<p role="status">{message}</p>}
  {!data?!error&&<p>Cargando candidaturas…</p>:<>
  <MailPanel apps={data} open={id=>{pick(id);filter('');search('');limit('')}} refresh={async()=>load(await request('/applications'))}/>
  <Stats rows={cohort} tracks={tracks}/>
  <CompareCV apps={cohort}/>
  <Conversions request={request} tracks={tracks} since={period?cutoff.toISOString():''} rows={data}/>
  <div className="flex gap-3 flex-wrap my-4">
    <input aria-label="Buscar candidaturas" placeholder="Puesto o empresa" value={query} onChange={e=>search(e.target.value)}/>
    <select aria-label="Filtrar por etapa" value={stage} onChange={e=>filter(e.target.value)}>
    <option value="">Todas las etapas</option><option value="due">Hoy y vencidas</option>
    {Object.entries(stages).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
  </div>
  {!active?<section className="empty">{data.length?'Sin coincidencias. Revisa los filtros.':'Marca una vacante como enviada para comenzar el seguimiento.'}</section>:
  <div className="tracker-grid"><section className="cases">{rows.map(a=>
   <button key={a.id} disabled={busy} aria-pressed={active.id===a.id} onClick={()=>{pick(a.id);show('');fail('')}}>
    <small>{a.company} · {day(new Date(a.submitted_at))}</small><strong>{a.title}</strong>
    <span>{stages[stageOf(a)]}</span>
    {a.events[0]?.next_action&&<small className={due(a)<=today?'urgent':''}>{a.events[0].due} {a.events[0].next_action}</small>}
   </button>)}</section>
   <Editor attributed={v=>load(prev=>prev?.map(row=>row.id===v.job_id?{...row,channel:v.channel,referral:v.referral}:row))} request={request} key={active.id+'-'+active.events[0]?.id} a={active} save={save} busy={busy}/>
  </div>}</>}
 </div>
}




