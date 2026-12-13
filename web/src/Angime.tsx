import {useEffect,useState} from 'react'
import {Bot,Check,MessageSquare,Send,ShieldCheck,UserRound} from 'lucide-react'
import {useApp,useQuery,type T} from './core'

type Mode='auto'|'review'|'manual'
type Row={id:string,patient_label:string,mode:Mode,waiting_staff:boolean,handoff_reason:string|null,last_text:string,last_sender:string,updated_at:string,outcome:string|null,closed:boolean,has_draft:boolean}
type Message={sender_type:'patient'|'ai'|'admin',text:string,at:string}
type Dialog={id:string,version:number,patient_label:string,mode:Mode,language:string,messages:Message[],draft:string|null,draft_source:'ai'|'template'|null,
 facts:{label:string,value:string}[],handoff_reason:string|null,wishes:string[],booking_id:string|null,outcome:string|null,closed:boolean,waiting_staff:boolean}
type Report={dialogs:number,first_response_seconds:number|null,booked_share:number|null,staff_share:number|null,freed_slots:number,refilled_slots:number,refilled_share:number|null}

const modes=(t:T):Record<Mode,[string,string]>=>({
 auto:[t('Автоматический','Автоматты'),t('Помощник отвечает на типовые вопросы по данным клиники.','Көмекші емхана деректері бойынша жауап береді.')],
 review:[t('С проверкой','Тексерумен'),t('ИИ готовит черновик, администратор правит и отправляет.','ЖИ жоба дайындайды, әкімші түзетіп жібереді.')],
 manual:[t('Ручной','Қолмен'),t('Диалог ведёт сотрудник. Автоответы приостановлены.','Диалогты қызметкер жүргізеді. Автожауаптар тоқтатылды.')]})
const clock=(iso:string)=>iso.slice(11,16)
const share=(v:number|null)=>v===null?'—':Math.round(v*100)+' %'

function Metrics(){
 const {t}=useApp()
 const {data}=useQuery<Report>('/clinic/angime/report')
 if(!data)return null
 const items:[string,string][]=[
  [t('Диалогов','Диалогтар'),String(data.dialogs)],
  [t('Первый ответ','Алғашқы жауап'),data.first_response_seconds===null?'—':data.first_response_seconds<60?data.first_response_seconds+' '+t('с','с'):Math.round(data.first_response_seconds/60)+' '+t('мин','мин')],
  [t('С записью в MyDoc','MyDoc-та жазылуы бар'),share(data.booked_share)],
  [t('Принял сотрудник','Қызметкер қабылдады'),share(data.staff_share)],
  [t('Места из листа ожидания','Күту тізімінен орындар'),data.freed_slots?`${data.refilled_slots} / ${data.freed_slots} · ${share(data.refilled_share)}`:'—']]
 return <section className="card stack"><h2>{t('Эффект Angime','Angime нәтижесі')}</h2>
 <div className="fields">{items.map(([k,v])=><div key={k}><div className="muted small">{k}</div><div className="metric">{v}</div></div>)}</div>
 <p className="small muted">{t('Канал — приложение MyDoc. Запись засчитывается только по ответу MyDoc. WhatsApp и Instagram не подключены.','Арна — MyDoc қолданбасы. Жазылу тек MyDoc жауабы бойынша есептеледі. WhatsApp пен Instagram қосылмаған.')}</p></section>
}

function Conversation({id}:{id:string}){
 const {t,api,run,busy}=useApp()
 const {data:d}=useQuery<Dialog>('/clinic/angime/dialogs/'+id)
 const [text,write]=useState('')
 useEffect(()=>{write(d?.draft??'')},[d?.id,d?.draft])
 if(!d)return <section className="card"><p>{t('Загрузка…','Жүктеу…')}</p></section>
 const post=(path:string,body:object,done:string)=>run(()=>api('/clinic/angime/dialogs/'+d.id+path,{...body,expected_version:d.version}),done)
 return <section className="card stack">
 <div className="between"><h2>{d.patient_label}</h2>
  {d.closed?<span className="badge">{t('Закрыт','Жабық')}</span>:d.waiting_staff?<span className="badge amber">{t('Ждёт сотрудника','Қызметкерді күтеді')}</span>:<span className="badge green">{t('Отвечает помощник','Көмекші жауап береді')}</span>}</div>
 {d.wishes.length>0&&<div className="stack"><strong className="small">{t('Пожелания пациента','Пациенттің тілектері')}</strong>
  <div className="row">{d.wishes.map(w=><span key={w} className="badge">{w}</span>)}</div></div>}
 {d.booking_id&&<div className="notice"><Check size={16}/> {t('Запись подтверждена MyDoc','Жазылу MyDoc-та расталды')} · {d.booking_id}</div>}
 <div className="stack" style={{maxHeight:360,overflowY:'auto'}}>
 {d.messages.map((m,i)=><div key={i} className="item" style={{alignSelf:m.sender_type==='patient'?'flex-start':'flex-end',maxWidth:'85%',display:'block',background:m.sender_type==='admin'?'var(--brand-soft)':undefined}}>
  <div className="small muted">{m.sender_type==='patient'?<UserRound size={13}/>:m.sender_type==='ai'?<Bot size={13}/>:<ShieldCheck size={13}/>} {m.sender_type==='patient'?d.patient_label:m.sender_type==='ai'?'Angime':t('Администратор','Әкімші')} · {clock(m.at)}</div>
  <div style={{whiteSpace:'pre-wrap'}}>{m.text}</div></div>)}
 </div>
 {!d.closed&&<>
 <div className="stack"><strong className="small">{t('Режим диалога','Диалог режимі')}</strong>
  <div className="row">{(Object.entries(modes(t)) as [Mode,[string,string]][]).map(([k,[label,hint]])=><button key={k} title={hint} className={k===d.mode?'':'secondary'} disabled={busy||k===d.mode} onClick={()=>post('/mode',{mode:k},t('Режим изменён','Режим өзгертілді'))}>{label}</button>)}</div>
  <p className="small muted">{modes(t)[d.mode][1]}</p></div>
 {d.facts.length>0&&<div className="stack"><strong className="small">{t('ИИ сверил с MyDoc','ЖИ MyDoc-пен тексерді')}</strong>
  {d.facts.map((f,i)=><div key={i} className="small"><Check size={13}/> {f.label} — {f.value}</div>)}</div>}
 <label className="stack">{d.draft_source==='ai'?t('Черновик ИИ — проверьте и отредактируйте','ЖИ жобасы — тексеріп, түзетіңіз'):d.draft_source==='template'?t('Шаблон ответа — проверьте перед отправкой','Жауап үлгісі — жібермес бұрын тексеріңіз'):t('Ответ пациенту','Пациентке жауап')}
  <textarea rows={4} maxLength={2000} value={text} onChange={e=>write(e.target.value)}/></label>
 <p className="small muted">{t('Пациент увидит ответ в чате MyDoc. Медицинские вопросы — только лечащему врачу.','Пациент жауапты MyDoc чатында көреді. Медициналық сұрақтар — тек емдеуші дәрігерге.')}</p>
 <div className="row">
  <button disabled={busy||!text.trim()} onClick={()=>post('/reply',{text:text.trim()},t('Ответ отправлен','Жауап жіберілді'))}><Send size={16}/>{t('Отправить','Жіберу')}</button>
  <button className="secondary" disabled={busy} onClick={()=>post('/close',{outcome:'waitlist'},t('Диалог закрыт','Диалог жабылды'))}>{t('Закрыть: лист ожидания','Жабу: күту тізімі')}</button>
  <button className="secondary" disabled={busy} onClick={()=>post('/close',{outcome:d.booking_id?'booked':'info'},t('Диалог закрыт','Диалог жабылды'))}>{d.booking_id?t('Закрыть: записан','Жабу: жазылды'):t('Закрыть: справка','Жабу: анықтама')}</button>
 </div></>}
 </section>
}

function Queue(){
 const {t,revision}=useApp()
 const {data,reload}=useQuery<Row[]>('/clinic/angime/dialogs')
 const [open,select]=useState<string>()
 useEffect(()=>{const timer=setInterval(reload,10000);return()=>clearInterval(timer)},[revision])
 const current=open??data?.find(r=>r.waiting_staff)?.id??data?.[0]?.id
 return <div className="grid">
 <section className="card stack"><div className="between"><h2>{t('Диалоги Angime','Angime диалогтары')}</h2><MessageSquare/></div>
 {data&&!data.length&&<p>{t('Пока нет диалогов. Они появятся, когда пациент напишет в чат MyDoc.','Әзірге диалог жоқ. Пациент MyDoc чатына жазғанда пайда болады.')}</p>}
 {data?.map(r=><button key={r.id} className={'item wide '+(r.id===current?'selected':'')} style={{display:'grid',gap:4,textAlign:'left'}} onClick={()=>select(r.id)}>
  <span className="between"><strong>{r.patient_label}</strong><span className="small muted">{clock(r.updated_at)}</span></span>
  <span className="small">{r.last_text}</span>
  <span className="row">{r.waiting_staff&&!r.closed&&<span className="badge amber">{t('Нужен сотрудник','Қызметкер керек')}</span>}
  <span className="badge">{modes(t)[r.mode][0]}</span>{r.has_draft&&<span className="badge green">{t('Есть черновик','Жоба бар')}</span>}
  {r.closed&&<span className="badge">{t('Закрыт','Жабық')}</span>}</span></button>)}
 </section>
 {current&&<Conversation key={current} id={current}/>}
 </div>
}

function Defaults(){
 const {t,api,run,busy}=useApp()
 const {data}=useQuery<{mode:Mode}>('/clinic/angime/settings')
 if(!data)return null
 return <section className="card stack"><h2>{t('Режим для новых диалогов','Жаңа диалогтар режимі')}</h2>
 {(Object.entries(modes(t)) as [Mode,[string,string]][]).map(([k,[label,hint]])=><button key={k} className={'item wide '+(k===data.mode?'selected':'')} style={{display:'grid',textAlign:'left'}} disabled={busy}
  onClick={()=>run(()=>api('/clinic/angime/settings',{mode:k}),t('Сохранено','Сақталды'))}><strong>{label}</strong><span className="small muted">{hint}</span></button>)}
 </section>
}

export default function Angime(){
 const {role}=useApp()
 return <div className="stack"><Metrics/>{role==='manager'?<Defaults/>:<Queue/>}</div>
}
