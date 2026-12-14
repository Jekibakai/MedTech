import {request} from './http'
import { useState } from 'react'
import { ArrowRight, ChevronRight, ClipboardList, HeartHandshake, Hospital, KeyRound, ShieldCheck, Stethoscope, UserRound, UsersRound } from 'lucide-react'
import {describe,type Session,type T} from './core'

export const names:Record<string,string>={aliya:'Алия',dana:'Дана Омарова',nurlan:'Нурлан',dina:'Дина',arman:'Арман',madina:'Мадина'}
export const roles=(t:T):Record<string,string>=>({patient:t('Пациент','Пациент'),doctor:t('Врач','Дәрігер'),registrar:t('Регистратор','Тіркеуші'),manager:t('Руководитель','Басшы'),helper:t('Помощник','Көмекші')})
export function Brand(){
 return <div className="brand"><svg width="36" height="36" viewBox="0 0 40 40" aria-hidden="true">
 <rect width="40" height="40" rx="13" fill="currentColor"/>
 <path d="M10 25V14c0-2 2-3 4-1l6 7 6-7c2-2 4-1 4 1v11" fill="none" stroke="var(--invert)" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round"/>
 <circle cx="20" cy="27" r="2.5" fill="var(--invert)"/></svg>MyDoc</div>
}

function Landscape(){
 return <svg className="scene" viewBox="0 0 580 380" aria-hidden="true">
 <defs>
 <g id="pine"><path fill="#075f57" d="M-2 0v-17h-14l9-18h-6l9-20h-5l10-27 10 27H6l8 20H9l9 18H3V0Z"/><path fill="#0b4d48" d="M1 0v-82l10 27H6l8 20H9l9 18H3V0Z"/></g>
 <pattern id="glass" width="29" height="36" patternUnits="userSpaceOnUse"><rect x="3" y="5" width="21" height="22" rx="1.5" fill="#27777a"/><path d="M4 6h19v7H4" fill="#165c62"/><path d="M4 19h19" stroke="#73b7ad"/></pattern>
 <linearGradient id="sunset" x2="0" y2="1"><stop stopColor="#ffcc87"/><stop offset="1" stopColor="#fa9471"/></linearGradient>
 </defs>
 <circle cx="378" cy="135" r="106" fill="url(#sunset)"/>
 <circle cx="378" cy="135" r="125" stroke="#fff" opacity=".23" fill="none"/>
 <path fill="#7ec3b6" d="M0 150L60 88l24 20 44-48 85 74 52-42 70 62 49-28 30 19 88-95 78 56v220H0Z"/>
 <path fill="#d8f2dc" d="m87 105 41-45 48 42-41-17-7 9-10-7zM445 112l57-62 78 56-64-31-10 11-10-12-15 22-6-4z"/>
 <path fill="#4aab9c" d="m0 91 98 86 69-51 78 77 80-39 78 16 105-73 72 34v191H0Z"/>
 <path fill="#248678" d="M0 165Q100 171 248 231T580 134v221H0Z"/>
 <g stroke="#ffedc3" fill="none" strokeWidth="2.4" strokeLinecap="round"><path d="M201 30q10 0 15 8 3-8 13-9M243 49q6 0 10 5 3-6 10-6M67 59q7-1 12 5 3-6 9-7"/></g>
 <path fill="#095950" d="M0 263q115-61 244 10t336-44v151H0Z"/>
 <use href="#pine" transform="translate(54 296) scale(1.7)"/><use href="#pine" transform="translate(93 271) scale(1.2)"/><use href="#pine" transform="translate(505 284) scale(1.8)"/>
 <path fill="#b5dad0" d="M133 163h302v145H133Z"/>
 <path fill="#fcf4dd" d="M127 158h313v10H127zM100 216h387v99H100z"/>
 <path fill="#8ec1b4" d="M435 168v48h52v99h-28v-90h-24V168z"/>
 <path fill="url(#glass)" d="M145 176h254v34H145zM116 216h333v74H116z"/>
 <path fill="#95c8bc" d="M224 127h126v187H224Z"/>
 <path fill="#fff8e2" d="M239 126h111v188H239z"/>
 <path fill="#ef795a" d="M286 144h17v17h17v17h-17v17h-17v-17h-17v-17h17Z"/>
 <path fill="#175f60" d="M257 234h75v81h-75Z"/>
 <path fill="#409687" d="M264 245h28v67h-28zM297 245h28v67h-28z"/>
 <path fill="#105751" d="M223 220h146v15H223Z"/><path fill="#53ac99" d="M217 215h146v13H217Z"/>
 <path fill="#c0dbc5" d="M246 313h97l25 21H221Z"/>
 <path fill="#fbe5b8" d="M0 325h580v55H0Z"/>
 <path fill="#82b8a0" d="M0 345h580v35H0Z"/>
 <path fill="#fbe5b8" d="m241 334 117-2 72 48H151z"/>
 <path fill="#0d6656" d="M0 281q51-37 105 15 38-34 68 13 33-19 56 17H0ZM580 224q-74-11-100 67-36-19-65 18-34-15-60 17h225Z"/>
 <path fill="#03483f" d="M0 301q59-5 88 25 49-21 110 7L87 380H0ZM580 278q-69-6-105 40-36-8-66 15l86 47h85Z"/>
 <use href="#pine" transform="translate(36 385) scale(2.5)"/><use href="#pine" transform="translate(539 373) scale(2.75)"/>
 </svg>
}

export default function Login({session,accept,t,language,invited}:{session:Session,accept:(s:Session)=>void,t:T,language:React.ReactNode,invited:boolean}){
 const [demo,toggle]=useState(session.demo)
 const [role,choose]=useState(invited?'helper':'patient')
 const [login,setLogin]=useState(''),[password,setPassword]=useState('')
 const [error,report]=useState(''),[busy,wait]=useState(false)
 const [patient,setPatient]=useState('aliya')
 const enter=async(role:string,login:string,password:string)=>{
   wait(true);report('')
   try{accept(await request(session,'/web/session',{role,login,password}))}catch(e){report(describe(t,e))}finally{wait(false)}
 }
 const options=[
  ['patient',patient,UserRound,t('Визиты и назначения','Қабылдаулар және тағайындаулар')],
  ['doctor','dana',Stethoscope,'Дана Омарова'],
  ['registrar','registrar',ClipboardList,t('Заявки и переносы','Өтінімдер мен ауыстырулар')],
  ['manager','manager',Hospital,t('Спрос и расписание','Сұраныс пен кесте')],
  ['helper','helper',HeartHandshake,t('Поездки и оплата','Сапарлар және төлем')]
 ] as const
 return <main className="login">
 <section className="intro">
 <Brand/>
 <div className="welcome"><h1>{t("Забота о здоровье","Денсаулыққа қамқорлық")}<br/>{t("в одном месте","бір жерде")}</h1><p>{t("Запись к врачу, результаты анализов и помощь близким вместе с Angime.","Дәрігерге жазылу, талдау нәтижелері және жақындарға көмек. Angime-мен бірге.")}</p></div>
 <Landscape/></section>
 <section className="entrance">
 <div className="between"><div className="on-mobile"><Brand/></div>{language}</div>
 <div className="loginform stack">
 <div><h1>{t("Вход в кабинет","Кабинетке кіру")}</h1><p className="muted">{invited?t("Войдите как помощник, чтобы открыть приглашение.","Шақыруды ашу үшін көмекші ретінде кіріңіз."):demo?t("Выберите демонстрационный профиль","Демо профильді таңдаңыз"):t("Введите данные своей учётной записи","Аккаунт деректерін енгізіңіз")}</p></div>
 {session.demo&&<div className="tabs"><button aria-pressed={demo} onClick={()=>toggle(true)}><UsersRound size={17}/>{t("Демо","Демо")}</button><button aria-pressed={!demo} onClick={()=>toggle(false)}><KeyRound size={16}/>{t("По паролю","Құпиясөзбен")}</button></div>}
 {error&&<div role="alert" className="notice">{error}</div>}
 {demo?<><div className="profiles">{options.map(([r,u,Icon,hint])=><button key={r} className="profile" disabled={busy} onClick={()=>enter(r,u,u+'-demo')}>
 <span className={'avatar '+r}><Icon size={22} strokeWidth={1.9}/></span>
 <span><strong>{roles(t)[r]}{r==='patient'?' · '+names[patient]:''}</strong><small>{hint}</small></span><ChevronRight size={18}/></button>)}</div>
 <label className="patient-select">{t('Пациент для демо','Демо пациент')}<select value={patient} onChange={e=>setPatient(e.target.value)}>{Object.keys(names).filter(n=>n!=='dana').map(k=><option value={k} key={k}>{names[k]}</option>)}</select></label>
 </>:<form className="stack" onSubmit={e=>{e.preventDefault();enter(role,login,password)}}>
 <label>{t("Роль","Рөл")}<select value={role} onChange={e=>choose(e.target.value)}>{Object.entries(roles(t)).filter(([k])=>session.demo||k==='patient'||k==='doctor'||(session.support?.staff_live&&['manager','registrar'].includes(k))).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
 <label>{t("Телефон или логин","Телефон немесе логин")}<input autoComplete="username" value={login} onChange={e=>setLogin(e.target.value)} required/></label>
 <label>{t("Пароль","Құпиясөз")}<input type="password" required autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)}/></label>
 <button disabled={busy}>{t('Войти','Кіру')}<ArrowRight size={18}/></button>
 </form>}
 {session.support?.care_web&&<button className="secondary" onClick={()=>location.assign('/care/')}>{t('Первый вход или код врача','Алғашқы кіру немесе дәрігер коды')}</button>}
 <div className="row muted small"><ShieldCheck size={16}/>{session.demo?t("Демо-режим · Все данные вымышлены","Демо режим · Барлық дерек ойдан шығарылған"):t("Защищённое соединение с MyDoc","MyDoc-пен қауіпсіз байланыс")}</div>
 </div></section>
 </main>
}
