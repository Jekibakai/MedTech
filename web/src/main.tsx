import {request} from './http'
import {useState,useEffect,useRef,type ComponentType} from 'react'
import {createRoot} from 'react-dom/client'
import {CalendarDays,FlaskConical,ClipboardList,Bus,HeartHandshake,Clock3,ListChecks,UserRoundX,ChartColumn,SlidersHorizontal,Bell,ChevronDown,LogOut,Menu,X,Sparkles,Building2,RotateCcw,RefreshCw,ArrowRight,Bot} from 'lucide-react'
import Login,{Brand,names,roles} from './Login'
import {AppContext,staffPage,describe,Problem,useQuery,useApp,type T,type Session,type Api} from './core'
import Booking from './Booking'
import Clinical from './Clinical'
import Demand from './Demand'
import Angime from './Angime'
import Radar from './Radar'
import {Radar as RadarIcon} from 'lucide-react'
import Travel from './Travel'
import '@fontsource-variable/manrope'
import './style.css'

const invitation=location.pathname==='/helper'?location.hash.slice(1):''
if(location.hash)history.replaceState(null,'',location.pathname)
type Nav=[string,string,ComponentType<{size:number}>,ComponentType]
function pages(t:T):Record<string,Nav[]>{
 return {
 patient:[
 ['/patient/visits',t('Мои визиты','Қабылдауларым'),CalendarDays,Booking],
 ['/patient/booking',t('Подобрать анализ','Талдауды таңдау'),FlaskConical,Booking],
 ['/patient/plan',t('План и история','Жоспар мен тарих'),ClipboardList,Clinical],
 ['/patient/trip',t('За один приезд','Бір сапарда'),Bus,Travel],
 ['/patient/helpers',t('Помощь близкого','Жақынның көмегі'),HeartHandshake,Travel]],
 doctor:[['/doctor/tasks',t('Приёмы и задачи','Қабылдаулар мен тапсырмалар'),ListChecks,Clinical],['/doctor/visits/demo-visit-16',t('Приём пациента','Пациентті қабылдау'),CalendarDays,Clinical]],
 registrar:[['/clinic/radar',t('Радар неявок','Келмеу қаупі'),RadarIcon,Radar],['/clinic/queue',t('Заявки','Өтінімдер'),ClipboardList,Booking],['/clinic/changes',t('Замены и переносы','Ауыстырулар'),UserRoundX,Booking],['/clinic/angime',t('Диалоги Angime','Angime диалогтары'),Bot,Angime]],
 manager:[['/clinic/radar',t('Радар неявок','Келмеу қаупі'),RadarIcon,Radar],['/clinic/demand',t('Спрос без записи','Жазылмаған сұраныс'),ChartColumn,Demand],['/clinic/settings',t('Правила лаборатории','Зертхана ережелері'),SlidersHorizontal,Booking],['/clinic/angime',t('Angime: режим и эффект','Angime: режим және нәтиже'),Bot,Angime]],
 helper:[['/helper',t('Помощь близкому','Жақынға көмек'),HeartHandshake,Travel]]}
}

type Visit={id:string,status:string,slot:{start:string,branch_id:string,duration_minutes?:number}}
function Overview({branches}:{branches:Record<string,string>}){
 const {t}=useApp()
 const {data,loading}=useQuery<{visits:Visit[]}>('/web/overview')
 const now=new Date()
 const visits=[...data?.visits??[]].sort((a,b)=>a.slot.start.localeCompare(b.slot.start))
 const upcoming=visits.filter(v=>new Date(v.slot.start)>=now&&v.status!=='cancelled')
 const past=visits.filter(v=>!upcoming.includes(v)).reverse()
 const locale=t('ru-RU','kk-KZ'),zone='Asia/Almaty'
 const day=(iso:string)=>new Date(iso).toLocaleDateString(locale,{timeZone:zone,weekday:'short',day:'numeric',month:'long'})
 const time=(iso:string)=>new Date(iso).toLocaleTimeString(locale,{timeZone:zone,hour:'2-digit',minute:'2-digit'})
 const statuses:Record<string,[string,string]>={
  created:[t('Запланирован','Жоспарланған'),''],confirmed:[t('Подтверждён','Расталды'),'green'],
  arrived:[t('Пришёл','Келді'),'green'],completed:[t('Завершён','Аяқталды'),'green'],
  no_show:[t('Неявка','Келмеді'),'amber'],cancelled:[t('Отменён','Болдырылмады'),'red']}
 const row=(v:Visit)=>{
  const [label,tone]=statuses[v.status]??[v.status,'']
  return <div key={v.id} className="item between"><div className="stack" style={{gap:2}}>
   <strong>{day(v.slot.start)} · {time(v.slot.start)}</strong>
   <span className="muted">{branches[v.slot.branch_id]??v.slot.branch_id}{v.slot.duration_minutes?` · ${v.slot.duration_minutes} ${t('мин','мин')}`:''}</span></div>
   <span className={'badge '+tone}>{label}</span></div>
 }
 return <section className="card stack">
 {loading&&<p role="status">{t('Загружаем визиты из MyDoc…','MyDoc-тан қабылдауларды жүктеп жатырмыз…')}</p>}
 {!loading&&!data&&<p role="alert">{t('Не удалось загрузить визиты. Обновите страницу кнопкой справа вверху.','Қабылдауларды жүктеу мүмкін болмады. Жоғарғы оң жақтағы түймемен жаңартыңыз.')}</p>}
 {data&&!visits.length&&<p>{t("Нет визитов","Қабылдаулар жоқ")}</p>}
 {upcoming.length>0&&<><h2>{t('Предстоящие','Алдағы')}</h2>{upcoming.map(row)}</>}
 {past.length>0&&<details open={!upcoming.length}><summary><h2 style={{display:'inline'}}>{t('Прошедшие и отменённые','Өткен және болдырылмаған')} · {past.length}</h2></summary><div className="stack" style={{marginTop:12}}>{past.map(row)}</div></details>}
 <div className="notice">{t('Дополнительные функции для этого филиала не подключены. Свяжитесь с регистратурой.','Бұл бөлімшеде қосымша қызметтер қолжетімсіз. Тіркеу бөліміне хабарласыңыз.')}</div></section>
}

type Event={id:string,path:string,kind:string,created:string,seen:number}
function Inbox(){
 const {t,run,api,go,revision}=useApp()
 const {data,reload}=useQuery<Event[]>('/web/notifications')
 const [open,show]=useState(false)
 useEffect(()=>{const timer=setInterval(reload,20000);return()=>clearInterval(timer)},[revision])
 const labels:Record<string,string>={
 offer:t("Новое предложение","Жаңа ұсыныс"),delay:t("Изменился срок готовности","Дайын болу мерзімі өзгерді"),
 decision:t("Ответ врача","Дәрігердің жауабы"),reuse:t("Новая проверка","Жаңа тексеру"),
 due:t("Наступил срок задачи","Тапсырма уақыты келді"),commitment:t("Новая договорённость","Жаңа келісім"),
 shift:t("Смена на согласовании","Ауысымды келісу"),approved:t("Смена согласована","Ауысым келісілді"),
 draft:t("Смена возвращена","Ауысым қайтарылды"),helper:t("Действие помощника","Көмекші әрекеті"),
 declined:t("Получен отказ","Бас тартылды"),confirmed:t("Запись подтверждена","Жазылу расталды"),
 expired:t("Предложение истекло","Ұсыныс мерзімі өтті"),moved:t("Перенос подтверждён","Ауыстыру расталды")}
 return <><button className="icon secondary" style={{position:'relative'}} aria-label={t("Уведомления","Хабарламалар")} onClick={()=>{show(!open);reload()}}><Bell size={19}/>{data?.some(e=>!e.seen)&&<i className="dot"/>}</button>
 {open&&<div className="popover stack"><div className="between"><h3>{t('Уведомления','Хабарламалар')}</h3><button className="icon link" aria-label={t('Закрыть','Жабу')} onClick={()=>show(false)}><X size={18}/></button></div>
 {!data?.length&&<p>{t('Пока нет событий','Әзірге оқиғалар жоқ')}</p>}
 {data?.map(e=><button key={e.id} className={'item '+(!e.seen?'selected':'')} onClick={()=>run(async()=>{await api('/web/notifications/'+e.id+'/read',{});show(false);go(e.path)})}>{labels[e.kind]??t('Обновление в MyDoc','MyDoc жаңартуы')} · {e.created.slice(11,16)}</button>)}</div>}</>
}

function Guide({nav,title}:{nav:Nav[],title:string}){
 const {go,t,path}=useApp()
 const [open,show]=useState(false)
 return <><button className="guide" onClick={()=>show(!open)}><Sparkles size={17}/>Angime</button>
 {open&&<div className="popover stack" style={{top:135}}>
 <div className="between"><h3>Angime · {title}</h3><button className="icon link" aria-label={t("Закрыть","Жабу")} onClick={()=>show(false)}><X size={18}/></button></div>
 <p>{t("Я помогу открыть нужную форму. Подтвердить действие сможете на её последнем шаге.","Қажетті үлгіні ашуға көмектесемін. Әрекетті соңғы қадамда растай аласыз.")}</p>
 {nav.map(([url,label])=><button key={url} className="secondary" onClick={()=>{show(false);if(path!==url)go(url)}}>{label}<ArrowRight size={16}/></button>)}
 <small>{t("Режим без генерации текста","Мәтін генерациясынсыз режим")}</small></div>}</>
}

function CareMenu({role,t,features=[]}:{role:string,t:T,features?:string[]}){
 const links=role==='patient'?[
  ['booking','Запись к врачу','Дәрігерге жазылу'],['chat','Чат Angime','Angime чаты'],
  ['records','Медкарта и документы','Медкарта және құжаттар'],['treatment','Лечение','Емдеу'],
  ['trends','Динамика анализов','Талдау динамикасы'],['family','Семья','Отбасы'],['payments','Оплата','Төлем']
 ]:role==='doctor'?[
  ['schedule','Расписание и протокол','Кесте және хаттама'],['patients','Пациенты','Пациенттер'],['services','Сервисы врача','Дәрігер қызметтері']
 ]:[]
 if(!links.length)return null
 if(features.includes('voice_angime')) links.unshift(['voice','Позвонить в клинику','Емханаға қоңырау шалу'])
 if(features.includes('drug_scan')) links.unshift(['stage3',role==='patient'?'Проверить лекарство':'Карточка препарата',role==='patient'?'Дәріні тексеру':'Дәрі картасы'])
 return <details className="care"><summary>{t('Медицинские сервисы','Медициналық қызметтер')}</summary>
 <nav>{links.map(([key,ru,kk])=><button key={key} onClick={()=>location.assign('/care/?open='+key+'&lang='+t('ru','kk'))}>{t(ru,kk)}</button>)}</nav></details>
}

function Cabinet({session:s,change,language,t,leave}:{session:Session,change:(s:Session)=>void,language:React.ReactNode,t:T,leave:()=>void}){
 const opt=s.options.find(o=>o.role===s.role&&o.branch===s.branch&&o.clinic===s.clinic)!
 const all=pages(t)[s.role]
 const allowed=all.filter(([path])=>staffPage(path,opt.features))
 const nav=allowed.length?allowed:all
 const enabled=!!opt.features.length
 const resolve=(p:string)=>nav.find(n=>n[0]===p||n[0].startsWith('/doctor/visits/')&&/^\/doctor\/visits\/[\w-]+$/.test(p))
 const [path,setPath]=useState(resolve(location.pathname)&&enabled?location.pathname:nav[0][0])
 const [drawer,menu]=useState(false),[busy,wait]=useState(false),[revision,bump]=useState(0)
 const [feedback,set]=useState<{message:string,error?:boolean,retry?:()=>void}>()
 const [clock,time]=useState(s.now)
 const pending=useRef(new Map<string,string>())
 const inFlight=useRef(false)
 const item=resolve(path)??nav[0]
 const Page=item[3]
 const go=(url:string)=>{
   if(!resolve(url))url=nav[0][0]
   if(location.pathname!==url)history.pushState(null,'',url)
   setPath(url);menu(false);set(undefined);window.scrollTo(0,0)
 }
 useEffect(()=>{
   history.replaceState(null,'',path)
   const back=()=>go(location.pathname)
   const refetch=()=>bump(n=>n+1)
   const restored=(e:PageTransitionEvent)=>{if(e.persisted)location.reload()}
   window.addEventListener('popstate',back);window.addEventListener('focus',refetch);window.addEventListener('pageshow',restored)
   return ()=>{window.removeEventListener('popstate',back);window.removeEventListener('focus',refetch);window.removeEventListener('pageshow',restored)}
 },[])
 useEffect(()=>{if(feedback&&!feedback.error){const id=setTimeout(()=>set(undefined),5000);return ()=>clearTimeout(id)}},[feedback])
 const report=(err:unknown,retry?:()=>void)=>{
   if(err instanceof Problem && (err.status===401||['context','csrf','forbidden'].includes(err.message))){
    location.replace('/login');return
   }
   if(err instanceof Problem&&err.status===403&&err.message!=='reauth')bump(n=>n+1)
   set({message:describe(t,err),error:true,retry})
 }
 const api:Api=async <R,>(url:string,body?:unknown,method?:string)=>{
    if(body===undefined&&!method)return request<R>(s,url)
    const op=[url,method,JSON.stringify(body)].join('|')
    const key=pending.current.get(op)??crypto.randomUUID()
    const reconcile=async()=>{
     set({message:t('Проверяем статус…','Күйді тексерудеміз…')})
     for(let i=0;i<3;i++){
       await new Promise(ok=>setTimeout(ok,500*2**i))
       try{
        const res=await request<{status:number,result:R}>(s,'/web/operations/'+key)
        if(res.status!==202){pending.current.delete(op);set(undefined);return res.result}
       }catch(e){if(e instanceof Problem&&e.status===404)return undefined;throw e}
     }
     throw new Problem(503,null)
    }
    if(pending.current.has(op)){
      const r=await reconcile()
      if(r!==undefined)return r
    }
    pending.current.set(op,key)
    try{
     const result=await request<R>(s,url,body,method,key)
     if((result as {status?:string})?.status==='pending'&&(result as {operation_id?:string}).operation_id){
        const final=await reconcile()
        if(final!==undefined)return final
        throw new Problem(503,null)
     }
     pending.current.delete(op);return result
    }catch(e){
      if(e instanceof Problem&&e.status<500){pending.current.delete(op);throw e}
      const final=await reconcile()
      if(final!==undefined)return final
      throw e
    }
 }
 const run=async(fn:()=>Promise<unknown>,msg?:string)=>{
   if(inFlight.current)return
   inFlight.current=true;wait(true);set(undefined)
   try{await fn();bump(n=>n+1);if(msg)set({message:msg})}
   catch(e){if(e instanceof Problem&&e.status===409)bump(n=>n+1);report(e)}
   finally{wait(false);inFlight.current=false}
 }
 const name=names[s.user]??roles(t)[s.role]
 return <AppContext.Provider value={{t,path,user:s.user,role:s.role,go,run,api,busy,report,revision,invite:invitation}}>
 <div className="shell">
 {drawer&&<button aria-label={t('Закрыть','Жабу')} className="overlay" onClick={()=>menu(false)}/>}
 <aside className={'side '+(drawer?'visible':'')}><div className="between"><Brand/><button className="icon link on-mobile" aria-label={t('Закрыть','Жабу')} onClick={()=>menu(false)}><X size={18}/></button></div>
 <div className="identity"><div className={'avatar '+s.role}>{name[0]}</div><div><strong>{name}</strong><small>{roles(t)[s.role]}</small></div></div>
 <nav>{(enabled?nav:nav.slice(0,1)).map(([url,title,Icon])=><button key={url} onClick={()=>go(url)} aria-current={item[0]===url?'page':undefined}><Icon size={20}/>{title}</button>)}</nav>
 {s.support?.care_web?<CareMenu role={s.role} t={t} features={opt.care_features}/>:['patient','doctor'].includes(s.role)&&
 <small role="status">{t('Медицинские сервисы появятся после обновления сервера.','Медициналық қызметтер сервер жаңартылғаннан кейін қолжетімді болады.')}</small>}
 <div className="foot stack">
 {s.demo&&s.role==='manager'&&<details><summary>{t("Управление демо","Демоны басқару")}</summary><p>{clock.slice(0,16).replace('T',' ')}</p>
 <button disabled={busy} className="link" onClick={()=>run(async()=>time((await api<{now:string}>('/web/demo/advance?minutes=1440',{})).now))}><Clock3 size={15}/>{t("На день вперёд","Бір күн алға")}</button>
 <button className="link" disabled={busy} onClick={()=>{if(confirm(t('Сбросить все изменения в демо для всех ролей?','Барлық рөлдер үшін демоны қалпына келтіру керек пе?')))run(async()=>{await api('/web/demo/reset',{});location.reload()})}}><RotateCcw size={15}/>{t('Сбросить демо','Демоны қалпына келтіру')}</button></details>}
 <button className="link" onClick={()=>run(async()=>{await request(s,'/web/session',undefined,'DELETE');leave()})}><LogOut size={18}/>{t('Выйти','Шығу')}</button></div></aside>
 <div className="work">
 <header>
 <button className="icon secondary on-mobile" onClick={()=>menu(true)} aria-label={t("Меню","Мәзір")}><Menu size={20}/></button>
 <label className="switcher"><Building2 size={20}/><strong>{opt.name} · {t(opt.title,({'Центральный филиал':'Орталық бөлімше','Северный филиал':'Солтүстік бөлімше','Филиал на Самале':'Самал бөлімшесі'} as Record<string,string>)[opt.title]??opt.title)}</strong><ChevronDown size={15}/>
 <select aria-label={t('Роль и филиал','Рөл және бөлімше')} value={s.options.indexOf(opt)} onChange={e=>{
    const {role,branch,clinic}=s.options[+e.target.value]
    run(async()=>{const next=await request<Session>(s,'/web/context',{role,branch,clinic});history.replaceState(null,'','/');change(next)})
 }}>{s.options.map((o,i)=><option key={i} value={i}>{roles(t)[o.role]} · {o.name} · {o.title}</option>)}</select></label>
 {language}{enabled&&s.demo&&<Inbox/>}
 </header>
 <main className="content stack">
 <div className="between"><div className="row muted small"><span className="badge amber">{s.demo?t('Демо','Демо'):'MyDoc'}</span>
 {s.demo&&clock.slice(0,10).split('-').reverse().join('.')} · Asia/Almaty (UTC+5)</div>
 {enabled&&<Guide nav={nav} title={item[1]}/>}</div>
 <div className="between"><h1>{item[1]}</h1>
 <button className="secondary icon" aria-label={t("Обновить","Жаңарту")} onClick={()=>bump(n=>n+1)}><RefreshCw size={16}/></button></div>
 {feedback&&<div role={feedback.error?'alert':'status'} className={'toast row '+(feedback.error?'error':'')}>{feedback.message}
 {feedback.retry&&<button className="link" onClick={()=>{set(undefined);feedback.retry?.()}}>{t("Повторить","Қайталау")}</button>}<button className="icon link" aria-label={t("Закрыть","Жабу")} onClick={()=>set(undefined)}><X size={18}/></button></div>}
 {busy&&<div className="progress"/>}
 {enabled?<Page key={path}/>:<Overview key={path} branches={Object.fromEntries(s.options.map(o=>[o.branch,o.title]))}/>}
 </main></div></div></AppContext.Provider>
}

function App(){
 const [kk,toggle]=useState(false),[session,change]=useState<Session>(),[error,fail]=useState(false)
 const init=()=>request<Session>({},'/web/session').then(s=>{change(s);fail(false);if(!s.user&&location.pathname==='/')history.replaceState(null,'','/login')}).catch(()=>fail(true))
 useEffect(()=>{void init()},[])
 const t:T=(ru,kz)=>kk?kz:ru
 const language=<button className="lang secondary" onClick={()=>{document.documentElement.lang=kk?'ru':'kk';toggle(!kk)}}>{kk?'РУС':'ҚАЗ'}</button>
 if(error)return <div className="entrance"><button onClick={init}>{t('Повторить подключение','Қайта қосылу')}</button></div>
 if(!session)return <div className="progress"/>
 return session.user?<Cabinet key={session.context} session={session} t={t} language={language} change={change} leave={()=>location.replace('/login')}/>:
 <Login session={session} accept={change} language={language} t={t} invited={!!invitation}/>
}
createRoot(document.getElementById('root')!).render(<App/>)
