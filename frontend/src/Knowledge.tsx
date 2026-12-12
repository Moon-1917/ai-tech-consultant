import {useState} from 'react'
import {ArrowUpRight,BookOpen,MessageSquare} from 'lucide-react'
import {api,Badge,Fields,Problem,Refresh,Sources,Source,useAction,useLoad} from './common'

type Case={id:number,question:string,status:string,reason:string,answer:string|null,version:number,evidence:unknown}
type Sync={running:boolean,articles:number,chunks:number,images:number,pending_images:number,failed:number,recent_runs:unknown[]}
export function Experts({version=0}:{version?:number}){
  const [n,update]=useState(0), {value,error}=useLoad<Case[]>('knowledge/escalations',n+version)
  return <section className="panel"><div className="panel-title"><h2>Expert questions</h2><Refresh onClick={()=>update(n+1)}/></div><Problem text={error}/>
    {value?.length===0&&<p className="empty">Questions that need an expert will appear here.</p>}
    {value?.map(c=><Expert key={c.id+'-'+c.version+'-'+c.status} item={c} refresh={()=>update(n+1)}/>)}</section>
}
function Expert({item,refresh}:{item:Case,refresh:()=>void}){
  const [answer,setAnswer]=useState(item.answer||''),action=useAction()
  return <details><summary>{item.question} <Badge>{item.status}</Badge></summary><p>{item.reason}</p><Fields value={item.evidence}/>
  <label>Expert answer<textarea value={answer} onChange={e=>setAnswer(e.target.value)}/></label><div className="actions">{[false,true].map(approved=>
  <button key={String(approved)} disabled={action.busy||!answer.trim()} onClick={()=>action.perform(async()=>{
    if(approved&&!confirm('Publish this answer to the shared knowledge base?'))return
    await api('knowledge/escalations/'+item.id+'/resolve',{answer,approved});refresh()
  })}>{approved?'Approve and publish':'Save draft'}</button>)}</div><Problem text={action.error}/></details>
}
export default function Knowledge(){
  const [q,setQ]=useState(''),[n,update]=useState(0),[limit,setLimit]=useState('10')
  const [result,setResult]=useState<{answer:string,status:string,sources:Source[],escalation_id?:number}>(),[tab,setTab]=useState('Ask')
  const sync=useLoad<Sync>('knowledge/ingestion/status',n),qAction=useAction(),crawl=useAction()
  return <><div className="tabs">{['Ask','Sources','Expert review'].map(t=><button className={t===tab?'chosen':''} onClick={()=>setTab(t)} key={t}>{t}</button>)}</div>
    {tab==='Ask'&&<section className="panel"><div className="section-icon"><MessageSquare/></div><h2>Ask a product question</h2><form onSubmit={e=>{e.preventDefault();qAction.perform(async()=>{setResult(undefined);setResult(await api('knowledge/query',{question:q}));update(n+1)})}}>
    <label>Question<textarea required value={q} onChange={e=>setQ(e.target.value)} placeholder="How do I change a membership plan?"/></label>
    <button className="primary" disabled={qAction.busy}>{qAction.busy?'Searching…':'Ask Knowledge Brain'}<ArrowUpRight size={16}/></button></form><Problem text={qAction.error}/>
    {result&&<div className="answer" aria-live="polite"><Badge>{result.status}</Badge><p>{result.answer}</p><Sources items={result.sources}/>{result.escalation_id&&<small>Expert question #{result.escalation_id}</small>}</div>}</section>}
    {tab==='Sources'&&<section className="panel"><div className="panel-title"><div className="section-icon"><BookOpen/></div><Refresh onClick={()=>update(n+1)}/></div><h2>Help center sync</h2><p>Read articles from the configured help center. A full sync can take several hours.</p>
    <div className="metrics">{sync.value&&Object.entries(sync.value).filter(([k,v])=>['articles','chunks','pending_images','failed'].includes(k)&&typeof v==='number').map(([k,v])=><div key={k}><strong>{String(v)}</strong><small>{k.replace('_',' ')}</small></div>)}</div>
    <label>Batch size<select value={limit} onChange={e=>setLimit(e.target.value)}><option value="10">10 articles</option><option value="50">50 articles</option><option value="">Full sitemap</option></select></label>
    <button className="primary" disabled={crawl.busy||sync.value?.running} onClick={()=>crawl.perform(async()=>{await api('knowledge/ingestion/run',{limit:limit?Number(limit):null});update(n+1)})}>{sync.value?.running?'Sync running':'Start sync'}</button>
    <Problem text={crawl.error||sync.error}/><details><summary>Recent sync history</summary><Fields value={sync.value?.recent_runs}/></details></section>}
    {tab==='Expert review'&&<Experts version={n}/>}</>
}

