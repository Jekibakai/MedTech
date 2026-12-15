// Browser date fields show DD.MM.YYYY; the form value stays ISO like the web input's.
export function dotted(iso: string) {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}:\d{2}))?/.exec(iso);
  return m ? `${m[3]}.${m[2]}.${m[1]}${m[4] ? ' ' + m[4] : ''}` : iso;
}

export function isoFrom(text: string, withTime: boolean) {
  const m = /^(\d{2})\.(\d{2})\.(\d{4})(?:[ ,]+(\d{2}:\d{2}))?$/.exec(text.trim());
  if (!m || withTime !== !!m[4]) return null;
  return `${m[3]}-${m[2]}-${m[1]}${m[4] ? 'T' + m[4] : ''}`;
}
