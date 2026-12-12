import {useEffect,useState} from 'react'
import {api,Badge,FieldEditor,Fields,label,Problem,Refresh,Sources,useAction,useLoad} from './common'
import type {Source} from './common'
type Requirement={id:string,description:string,acceptance:string}
type ChangeKind='new'|'modified'|'removed'|'unchanged'
type Artifact=Record<string,unknown>&{
  scope:{requirements:Requirement[]},changes:Record<ChangeKind,string[]>,
  capabilities:{requirement_id:string,status:string,answer:string,sources:Source[]}[],
  validation:{quote_extra:string[]}
}
type HistoryItem={revision:number,action:string,at:string,note:string}
type Meeting={id:string,project:string,title:string,status:string,version:number,revision:number,updated_at:string,
  stage?:string,error?:string,transcript?:string,history?:HistoryItem[],document?:Artifact,previous_requirements?:Requirement[]}
const sectionTitles:Record<string,string>={scope:'Scope of work',capabilities:'Product evidence',estimate:'Developer estimate',
  changes:'Scope changes',validation:'Scope review',proposal:'Client proposal'}

function Changes({doc,previous}:{doc:Artifact,previous:Requirement[]}) {
  const ids:ChangeKind[]=['new','modified','removed','unchanged']
  return <>{ids.map(kind=><div key={kind}><strong>{label(kind)} ({doc.changes[kind].length})</strong>
    <ul>{doc.changes[kind].map(id=>{
      const before=previous.find(r=>r.id===id),after=doc.scope.requirements.find(r=>r.id===id)
      return <li key={id}><b>{id}</b> · {after?.description||before?.description||id}
        {kind==='modified'&&before&&after&&<div><small>Previously</small><div>{before.description} · {before.acceptance}</div>
          <small>Revised acceptance</small><div>{after.acceptance}</div></div>}
        {doc.validation.quote_extra.includes(id)&&<Badge>Requires separate quotation</Badge>}</li>})}</ul></div>)}</>
}

function Snapshot({base,revision}:{base:string,revision:number}) {
  const {value,error}=useLoad<Artifact>(base+'/history/'+revision)
  return <><Problem text={error}/>{value?<Fields value={value}/>:!error&&<p>Loading revision…</p>}</>
}
export default function Meetings(){
  const [n,update]=useState(0),[id,select]=useState(''),[project,p]=useState(''),[title,t]=useState(''),[transcript,write]=useState('')
  const list=useLoad<Meeting[]>('meetings/meetings',n),a=useAction()
  return <><section className="panel"><h2>Import a meeting</h2><form onSubmit={e=>{e.preventDefault();a.perform(async()=>{const v=await api<Meeting>('meetings/meetings',{project,title,transcript});update(n+1);select(v.id);t('');write('')})}}>
    <div className="pair"><label>Project<input required maxLength={100} value={project} onChange={e=>p(e.target.value)} placeholder="Reuse this name for follow-ups"/></label><label>Meeting title<input required maxLength={160} value={title} onChange={e=>t(e.target.value)} placeholder="Discovery meeting"/></label></div>
    <label>Transcript<textarea required maxLength={240000} rows={5} value={transcript} onChange={e=>write(e.target.value)} placeholder="Paste the conversation or choose a text file"/></label>
    <div className="actions"><label className="file">Choose .txt file<input type="file" accept=".txt,text/plain" onChange={e=>{const f=e.target.files?.[0];if(f)a.perform(async()=>{
      if(f.size>960000)throw new Error('Choose a transcript of up to 240,000 characters.')
      const content=await f.text()
      if(content.length>240000)throw new Error('Choose a transcript of up to 240,000 characters.')
      write(content);if(!title)t(f.name.replace(/\.txt$/i,'').slice(0,160))
    })}}/></label><button className="primary" disabled={a.busy}>Save transcript</button></div></form><Problem text={a.error}/></section>
    <section className="panel"><div className="panel-title"><h2>Meeting history</h2><Refresh onClick={()=>update(n+1)}/></div><Problem text={list.error}/>{list.value?.length===0&&<p className="empty">Saved meetings will appear here.</p>}
    {list.value?.map(x=><button className={'row '+(id===x.id?'selected':'')} key={x.id} onClick={()=>select(x.id)}><b>{x.title}</b><span>{x.project} · v{x.version}</span><Badge>{x.status}</Badge></button>)}</section>
    {id&&<MeetingReview key={id} id={id} refresh={()=>update(n+1)}/>}</>
}
function MeetingReview({id,refresh}:{id:string,refresh:()=>void}){
  const [n,update]=useState(0),item=useLoad<Meeting>('meetings/meetings/'+id,n),a=useAction()
  const [edit,setEdit]=useState<Record<string,unknown>|null>(null),[note,setNote]=useState('')
  const [stage,setStage]=useState('')
  const [revision,showRevision]=useState<number|null>(null)
  const running=item.value?.status==='processing'
  useEffect(()=>{
    if(!a.busy&&!running)return
    let active=true
    const timer=setInterval(()=>{api<Meeting>('meetings/meetings/'+id).then(record=>{
      if(!active)return
      setStage(record.stage||record.status)
      if(running&&!a.busy&&record.status!=='processing')update(v=>v+1)
    }).catch(()=>{})},2000)
    return()=>{active=false;clearInterval(timer)}
  },[a.busy,running,id])
  const x=item.value
  if(!x)return item.error?<Problem text={item.error}/>:<p role="status">Loading meeting…</p>
  const base='meetings/meetings/'+id
  function done(){update(v=>v+1);refresh();setEdit(null);setStage('')}
  function review(action:string){a.perform(async()=>{
    if(action==='approve'&&!confirm('Approve this proposal for client export?'))return
    await api(base+'/review',{action,note,revision:x!.revision,...(action==='edit'?{document:edit}:{})});done()
  })}
  return <section className="panel"><div className="panel-title"><h2>{x.title}</h2><Badge>{x.status}</Badge></div><details><summary>Original transcript</summary><blockquote>{x.transcript}</blockquote></details>
    {(['received','blocked','failed'].includes(x.status)||(running&&Date.now()-Date.parse(x.updated_at)>1800000))&&
      <button className="primary" disabled={a.busy} onClick={()=>a.perform(async()=>{try{await api(base+'/process',{})}finally{done()}})}>{a.busy?'Processing…':'Generate scope and estimate'}</button>}
    {(a.busy||running)&&(stage||x.stage)&&<p role="status">{label(stage||x.stage!)}</p>}<Problem text={a.error||x.error}/>
    {x.document&&<>{Object.entries(edit||x.document).map(([k,v])=><details key={k} open={k==='scope'}><summary>{sectionTitles[k]||label(k)}</summary>
      {k==='capabilities'?x.document!.capabilities.map(c=><div key={c.requirement_id}><b>{c.requirement_id}</b> <Badge>{c.status}</Badge>
        <p>{c.answer}</p><Sources items={c.sources}/></div>):
       k==='changes'?<Changes doc={x.document!} previous={x.previous_requirements||[]}/>:
       edit?<FieldEditor value={v} change={w=>setEdit({...edit,[k]:w})}/>:<Fields value={v}/>}</details>)}
    <label>Review note<textarea rows={2} value={note} onChange={e=>setNote(e.target.value)}/></label><div className="actions">
    {edit?<><button disabled={a.busy} onClick={()=>review('edit')}>Save edits</button><button onClick={()=>setEdit(null)}>Cancel</button></>:<button disabled={a.busy} onClick={()=>setEdit(structuredClone(x.document!))}>Edit document</button>}
    {x.status==='draft'&&<button disabled={a.busy||!!edit} onClick={()=>review('submit')}>Send for review</button>}{x.status==='review'&&['approve','reject'].map(act=><button disabled={a.busy||!!edit} key={act} onClick={()=>review(act)}>{label(act)}</button>)}</div>
    <div className="actions">{['scope','estimate',...(x.status==='approved'?['proposal']:[])].map(k=><a className="download" href={'/api/'+base+'/export/'+k} download={k+'-v'+x.version+'.md'} key={k}>Download {k}</a>)}</div></>}
    <details><summary>Version history</summary><ol>{x.history?.map(h=><li key={h.revision}>
      <strong>Revision {h.revision} · {label(h.action)}</strong> <time dateTime={h.at}>{new Date(h.at).toLocaleString()}</time>
      {h.note&&<p>{h.note}</p>}{['draft','submit','approve','reject','edit'].includes(h.action)&&
        <button type="button" onClick={()=>showRevision(revision===h.revision?null:h.revision)}>{revision===h.revision?'Close revision':'View revision '+h.revision}</button>}
      {revision===h.revision&&<Snapshot base={base} revision={h.revision}/>}</li>)}</ol></details></section>
}

