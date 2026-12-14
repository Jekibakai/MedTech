import * as platform from './platform'
import {useState} from 'react'
import {ArrowRight,Check,ChartNoAxesCombined,Clock,Send} from 'lucide-react'
import {useApp,useQuery,money,type T} from './core'

function reasons(t:T): Record<string,string> {
 return {
  evening:t("Нет окон после 18:00","18:00-ден кейін бос уақыт жоқ"),
  saturday:t("Нет субботнего приёма","Сенбіде қабылдау жоқ"),
  price:t("Не подходит цена","Бағасы сәйкес келмейді"),
  specialist:t("Нет специалиста","Маман жоқ")
 }
}

export function DemandForm({initial='arai-lab'}:{initial?:string}){
 const {t,run,busy,api}=useApp()
 const [intent_id]=useState(()=>platform.uuid())
 const [service,pick]=useState(initial)
 const [reason,choose]=useState("evening")
 const [consent,allow]=useState(false)
 const [start,from]=useState('18:00'),[finish,to]=useState('21:00')
 return <section className="stack item">
 <h3>{t('Почему не получилось записаться?','Неліктен жазыла алмадыңыз?')}</h3>
 <label>{t('Услуга','Қызмет')}<select value={service} onChange={e=>pick(e.target.value)}>
 <option value="arai-lab">{t('Анализ крови','Қан талдауы')}</option><option value="arai-therapist">{t('Приём терапевта','Терапевт қабылдауы')}</option></select></label>
 <select aria-label={t('Причина','Себеп')} value={reason} onChange={e=>choose(e.target.value)}>
 {Object.entries(reasons(t)).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
 <div className="fields"><label>{t('Удобно с','Басталуы')}<input type="time" value={start} onChange={e=>from(e.target.value)}/></label>
 <label>{t('До','Дейін')}<input type="time" value={finish} onChange={e=>to(e.target.value)}/></label></div>
 <label><input type="checkbox" checked={consent} onChange={e=>allow(e.target.checked)}/>{t('Сообщить, когда появится время','Уақыт шыққанда хабарлаңыз')}</label>
 <button className="secondary" disabled={busy||finish<=start} onClick={()=>run(()=>api('/patient/demand-events',{intent_id,service,reason,consent,start,finish}),t('Ответ сохранён','Жауап сақталды'))}>{t('Отправить ответ','Жауап жіберу')}</button></section>
}

type Filters={period:string,source:string,weekday:string,service:string,after:string,until:string}
type Model={day:string,start:string,finish:string,minutes:number,pause:number,room:string,price:number|null,reason:string,filters:Filters}
type Shift={id:string,version:number,model:Model,status:string,available:number,fits:number|null,estimate:number|null}
type Report={people:number|null,requests:number|null,reasons:Record<string,number|null>,offered:number|null,booked:number|null,completed:number|null,updated:string,shifts:Shift[]}
function summary(m:Model,t:T){
 return <><h3>{m.day.split('-').reverse().join('.')} · {m.start.slice(0,5)} – {m.finish.slice(0,5)}</h3><p className="muted small">{t("Кабинет","Бөлме")} {m.room} · {m.minutes} {t('мин на визит','мин қабылдау')} · {t('Перерыв','Үзіліс')} {m.pause} {t('мин','мин')}</p></>
}
function Action({s,action,label}:{s:Shift,action:string,label:string}){
 const {busy,run,api,t}=useApp()
 return <button className={action==='reject'?'secondary':''} disabled={busy} onClick={()=>run(async()=>{
  const r=await api<{verified?:boolean}>('/clinic/shifts/'+s.id+'/actions',{action,expected_version:s.version})
  if(r.verified===false)throw new Error()
 },action==='reconcile'?t('Смена есть в расписании','Ауысым кестеде бар'):t('Статус обновлён','Күйі жаңартылды'))}>
 {action==='submit'?<Send size={16}/>:<Check size={16}/>}{label}</button>
}
export function ShiftRequests(){
 const {t}=useApp()
 const {data}=useQuery<Shift[]>('/doctor/shifts')
 return data?.map(s=><div className="card stack" key={s.id}>
 <h2>{t('Согласование смены','Ауысымды келісу')}</h2>
 {summary(s.model,t)}
 <div className="row"><Action s={s} action="approve" label={t('Согласовать','Келісу')}/><Action s={s} action="reject" label={t('Отклонить','Бас тарту')}/></div></div>)
}

export default function Demand(){
 const {t,busy,run,api}=useApp()
 const [filters,set]=useState({period:"sample",source:"all",service:"all",weekday:"-1",after:"00:00",until:"23:59"})
 const [reason,choose]=useState('evening')
 const [edit,modify]=useState<Shift>()
 const [model,update]=useState({day:'2026-12-21',start:'18:00',finish:'21:00',minutes:15,pause:0,room:'101',price:8000 as number|null})
 const [open,show]=useState(false)
 const {data,loading}=useQuery<Report>('/clinic/demand?'+new URLSearchParams(filters))
 const fields=(k:keyof Filters)=>({value:filters[k],onChange:(e:{target:{value:string}})=>{set({...filters,[k]:e.target.value});modify(undefined)}})
 const labels:Record<string,string>={draft:t('Проект','Жоба'),awaiting_doctor:t('У врача','Дәрігерде'),approved:t('Согласовано','Келісілді'),published:t('Опубликовано','Жарияланды')}
 const display=(n:number|null)=>n??'< 3'
 const options=(o:Record<string,string>)=>Object.entries(o).map(([k,v])=><option key={k} value={k}>{v}</option>)
 const plan=(key:string)=>{
   choose(key);modify(undefined);show(true)
   update({...model,...(key==='evening'?{day:'2026-12-21',start:'18:00',finish:'21:00'}:{day:'2026-12-19',start:'09:00',finish:'12:00'})})
 }
 return <div className="stack">
 <div className="card stack">
 <div className="fields">
 <label>{t('Период','Кезең')}<select {...fields('period')}>{options({sample:t("7–13 декабря · демо","7–13 желтоқсан · демо"),current:t("Последние 7 дней","Соңғы 7 күн")})}</select></label>
 <label>{t("Услуга","Қызмет")}<select {...fields('service')}>{options({all:t('Все услуги','Барлық қызметтер'),'arai-therapist':t('Терапевт','Терапевт'),'arai-lab':t('Анализ крови','Қан талдауы')})}</select></label>
 <label>{t('Источник','Дереккөз')}<select {...fields("source")}>{options({all:t("Все каналы","Барлық арналар"),chat:"Angime",web:t("Сайт","Сайт")})}</select></label>
 <label>{t('День недели','Апта күні')}<select {...fields("weekday")}><option value="-1">{t("Все дни","Барлық күндер")}</option>{t("Пн Вт Ср Чт Пт Сб Вс","Дс Сс Ср Бс Жм Сб Жс").split(" ").map((d,i)=><option key={i} value={i}>{d}</option>)}</select></label>
 <label>{t("С","Басталуы")}<input type="time" {...fields('after')}/></label>
 <label>{t("До","Дейін")}<input type="time" {...fields('until')}/></label>
 </div>
 {data&&<div className="fields">{[t("Пациенты","Пациенттер"),t("Без записи","Жазылмаған"),t("Предложено","Ұсынылды"),t("Записались","Жазылды"),t("Пришли","Келді")].map((title,i)=><div key={title}><div className="muted small">{title}</div><div className="metric">{display([data.people,data.requests,data.offered,data.booked,data.completed][i])}</div></div>)}</div>}
 </div>
 {loading&&!data&&<p>{t("Загрузка…","Жүктеу…")}</p>}
 {data&&<div className="grid">
 <section className="stack">
 <div className="card stack">
 <div className="between"><h2>{t("Причины отказа","Бас тарту себептері")}</h2><ChartNoAxesCombined/></div>
 {Object.entries(reasons(t)).map(([key,v])=><button className={'item wide '+(key===reason?'selected':'')} style={{display:'grid',gap:12,justifyContent:'stretch',textAlign:'left'}} key={key} onClick={()=>plan(key)}>
 <span className="between">{v}<strong>{display(data.reasons[key])}</strong></span>
 <span style={{background:'#e2ece9',borderRadius:8}}><span style={{display:'block',height:7,borderRadius:8,background:key===reason?'#00877b':'#81bbb1',width:(data.reasons[key]??0)/Math.max(1,...Object.values(data.reasons).map(v=>v??0))*100+'%'}}/></span>
 </button>)}
 <p className="small muted">{t('Группы менее трёх человек скрыты. Обновлено','Үш адамнан аз топтар жасырылған. Жаңартылды')} {data.updated.slice(11,16)}</p>
 </div>
 </section>
 <section className="stack">
 <div className="card stack">
 <span className="badge green"><Clock size={14}/>{reasons(t)[reason]}</span>
 <h2>{t('Дополнительная смена','Қосымша ауысым')}</h2>
 <p>{t("Дана Омарова · Приём терапевта","Дана Омарова · Терапевт қабылдауы")}</p>
 {!open?<button onClick={()=>plan(reason)}>{t("Смоделировать смену","Ауысымды модельдеу")}<ArrowRight size={16}/></button>:
 <form className="stack" onSubmit={e=>{e.preventDefault();run(async()=>{
    await api('/clinic/shifts/preview',{...model,filters,reason,id:edit?.id,expected_version:edit?.version});show(false);modify(undefined)
 })}}>
 <div className="fields">{(['day','start','finish','minutes','pause','price','room'] as const).map((k,i)=><label key={k}>
 {[t("Дата","Күні"),t("Начало","Басы"),t("Конец","Соңы"),t("Визит, мин","Қабылдау, мин"),t("Перерыв, мин","Үзіліс, мин"),t("Цена, ₸","Баға, ₸"),t("Кабинет","Бөлме")][i]}
 {k==='room'?<select value={model[k]} onChange={e=>update({...model,room:e.target.value})}><option>101</option><option>102</option></select>:
 <input type={i===0?'date':i<3?'time':'number'} min={i===3?10:i>3?0:undefined} max={i===3||i===4?120:undefined} required={k!=='price'} value={model[k]??''} onChange={e=>update({...model,[k]:i<3?e.target.value:e.target.value?Number(e.target.value):null})}/>}</label>)}</div>
 <button disabled={busy}>{edit?t("Пересчитать и согласовать заново","Қайта есептеу және келісу"):t("Рассчитать","Есептеу")}</button>
 </form>}
 </div>
 {data.shifts.slice().reverse().map(s=><div className="card stack" key={s.id}>
 <span className="badge">{labels[s.status]}</span>{summary(s.model,t)}
 <p>{t('Подходящих мест','Қолайлы орындар')} · {display(s.fits)} / {s.available}</p>
 <div><div className="metric">{s.estimate===null?'—':money(s.estimate)}</div>
 <p className="muted small">{t('Верхняя оценка при полной записи. Оплаты учитываются отдельно.','Толық жазылғандағы жоғарғы баға. Төлемдер бөлек есептеледі.')}</p></div>
 <div className="row">
 {s.status==="draft"&&s.available>0&&<Action s={s} action="submit" label={t("Направить врачу","Дәрігерге жіберу")}/>}
 {s.status==="approved"&&<Action s={s} action="publish" label={t("Опубликовать","Жариялау")}/>}
 {s.status==="published"?<Action s={s} action="reconcile" label={t("Сверить","Тексеру")}/>:
 <button className="secondary" onClick={()=>{modify(s);set(s.model.filters);choose(s.model.reason);update(s.model);show(true)}}>{t("Изменить","Өзгерту")}</button>}</div></div>)}
 </section></div>}
 </div>
}
