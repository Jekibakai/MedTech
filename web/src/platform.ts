// Browser bindings for the clinic workflows. Metro supplies the native implementations.
export const origin = location.origin
export const uuid = () => crypto.randomUUID()
export const values = (form: HTMLFormElement) => new FormData(form)
export const active = () => !document.hidden
export function focus(refresh: () => void) {
  window.addEventListener('focus', refresh)
  return { remove: () => window.removeEventListener('focus', refresh) }
}
export const share = (url: string) => navigator.clipboard.writeText(url)
export const clipboard = true
