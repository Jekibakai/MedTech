import {createContext, useContext, useEffect, useState} from 'react'

export type T = (ru:string, kk:string)=>string
export type Api = <R = unknown>(url:string, body?:unknown, method?:string)=>Promise<R>
export type Option={role:string,clinic:string,branch:string,name:string,title:string,features:string[],care_features?:string[]}
export type Session=Option & {support?:{clinic_api:number;care_web:boolean;staff_demo:boolean;staff_live?:boolean};csrf:string,context:string,user:string,options:Option[],demo:boolean,now:string}
export type AppState = {
 t:T; path:string; user:string; role:string; invite:string; go:(path:string)=>void;
 api:Api; run:(callback:()=>Promise<unknown>,message?:string)=>Promise<void>; busy:boolean;
 revision:number; report:(error:unknown, retry?:()=>void)=>void
}
export const AppContext=createContext<AppState>(null!)
export const useApp=()=>useContext(AppContext)
export const money=(n:number)=>new Intl.NumberFormat('ru-RU').format(n)+' ₸'
export function useQuery<R>(url:string|null){
 const {api,revision,report}=useApp()
 const [state,set]=useState<{url:string,data:R}>()
 const [tick,refresh]=useState(0)
 const [loading,wait]=useState(!!url)
 const reload=()=>refresh(n=>n+1)
 useEffect(()=>{
   if(!url){set(undefined);wait(false);return}
   let alive=true
   wait(true)
   api<R>(url).then(data=>{if(alive)set({url,data})}).catch(error=>{
      if(alive){set(undefined);report(error,reload)}
   }).finally(()=>{if(alive)wait(false)})
   return ()=>{alive=false}
 },[url,tick,revision])
 return {data:state?.url===url?state?.data:undefined,loading,reload}
}

export class Problem extends Error {
 constructor(public status:number,public info:any){super(info?.detail||info?.error?.code||'offline')}
}

export function describe(t:T,err:unknown){
 if(!(err instanceof Problem))return t('Нет связи. Проверьте подключение и повторите.','Байланыс жоқ. Қосылымды тексеріп, қайталаңыз.')
 if(err.message==='reauth')return t('Проверьте пароль для подтверждения.','Растау құпиясөзін тексеріңіз.')
 if(err.status===401)return t('Войдите ещё раз. Проверьте логин и пароль.','Қайта кіріңіз. Логин мен құпиясөзді тексеріңіз.')
 if(err.status===403)return t('Доступ закрыт. Проверьте роль и филиал.','Қолжетімсіз. Рөлді және филиалды тексеріңіз.')
 if(err.status===409){
   const {previous,current}=err.info
   const diff=previous&&current?' '+[previous,current].map(v=>[v.start?.slice(11,16),v.price!=null?money(v.price):null].filter(Boolean).join(' · ')).join(' → '):''
   return t('Условия изменились. Обновите и подтвердите заново.','Шарттар өзгерді. Жаңартып, қайта растаңыз.')+diff
 }
 if(err.status===422)return t('Проверьте заполнение полей и выбранные даты.','Толтырылған өрістер мен күндерді тексеріңіз.')
 if(err.status===404)return t('Данные не найдены. Обновите страницу.','Деректер табылмады. Бетті жаңартыңыз.')
 return t('Сервис временно недоступен. Попробуйте ещё раз.','Қызмет уақытша қолжетімсіз. Қайталап көріңіз.')
}

// Staff permissions are narrower on MD. Use the same list for web and native navigation.
// Section paths and titles shared by the website and the native app.
export type Section=readonly [path:string, ru:string, kk:string]
export const sections:Record<string,readonly Section[]>={
 patient:[
  ['/patient/visits','Мои визиты','Қабылдауларым'],
  ['/patient/booking','Подобрать анализ','Талдауды таңдау'],
  ['/patient/plan','План и история','Жоспар мен тарих'],
  ['/patient/trip','За один приезд','Бір сапарда'],
  ['/patient/helpers','Помощь близкого','Жақынның көмегі']],
 doctor:[['/doctor/tasks','Приёмы и задачи','Қабылдаулар мен тапсырмалар'],['/doctor/visits/demo-visit-16','Приём пациента','Пациентті қабылдау']],
 registrar:[['/clinic/radar','Радар неявок','Келмеу қаупі'],['/clinic/queue','Заявки','Өтінімдер'],['/clinic/changes','Замены и переносы','Ауыстырулар'],['/clinic/angime','Диалоги Angime','Angime диалогтары']],
 manager:[['/clinic/radar','Радар неявок','Келмеу қаупі'],['/clinic/demand','Спрос без записи','Жазылмаған сұраныс'],['/clinic/settings','Правила лаборатории','Зертхана ережелері'],['/clinic/angime','Angime: режим и эффект','Angime: режим және нәтиже']],
 helper:[['/helper','Помощь близкому','Жақынға көмек']]
}
export function staffPage(path:string, features:string[]){
 const feature:Record<string,string>={
  '/clinic/radar':'radar','/clinic/angime':'A01','/clinic/queue':'W01',
  '/clinic/changes':'W04','/clinic/demand':'W03','/clinic/settings':'W01'
 }
 return !feature[path] || features.includes(feature[path])
}
