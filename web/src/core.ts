import {createContext, useContext, useEffect, useState} from 'react'

export type T = (ru:string, kk:string)=>string
export type Api = <R = unknown>(url:string, body?:unknown, method?:string)=>Promise<R>
export type Option={role:string,clinic:string,branch:string,name:string,title:string,features:string[]}
export type Session=Option & {csrf:string,context:string,user:string,options:Option[],demo:boolean,now:string}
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

export async function request<R>(session:Partial<Session>, url:string, body?:unknown,
 method=body===undefined?'GET':'POST',key?:string):Promise<R>{
 const headers:Record<string,string>={'X-Web-Context':session.context||''}
 if(method!=='GET'){
   headers['Content-Type']='application/json'
   headers['X-CSRF-Token']=session.csrf||''
   headers['Idempotency-Key']=key||crypto.randomUUID()
 }
 const res=await fetch('/api/v1'+url,{headers,method,body:JSON.stringify(body),cache:'no-store',
   signal:AbortSignal.timeout(25000)})
 const data=await res.json().catch(()=>null)
 if(!res.ok)throw new Problem(res.status,data)
 return data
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
