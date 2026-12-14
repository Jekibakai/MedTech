// Only a standalone choice can select an offer. Never interpret a request as consent to book.
const ordinal = [
  /^(?:1|перв(?:ый|ую|ое|ая)|бірінші(?:сі|сін)?)$/,
  /^(?:2|втор(?:ой|ую|ое|ая)|екінші(?:сі|сін)?)$/,
  /^(?:3|трет(?:ий|ью|ье|ья)|үшінші(?:сі|сін)?)$/,
  /^(?:4|четв[её]рт(?:ый|ую|ое|ая)|төртінші(?:сі|сін)?)$/,
  /^(?:5|пят(?:ый|ую|ое|ая)|бесінші(?:сі|сін)?)$/,
];
export function voiceChoice(text: string, count: number) {
  const choice = text
    .trim()
    .toLowerCase()
    .replace(/[.!?,]+$/u, '')
    .replace(/ (вариант|окно|нұсқа)$/u, '');
  const index = ordinal.findIndex((pattern) => pattern.test(choice));
  return index >= 0 && index < count ? index : null;
}
