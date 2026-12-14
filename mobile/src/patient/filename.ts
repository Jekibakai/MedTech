/** Имя из Content-Disposition (filename* по RFC 6266, иначе filename), без символов пути. */
export function fileNameFrom(disposition: string | null, fallback: string): string {
  const extended = disposition && /filename\*=UTF-8''([^;]+)/i.exec(disposition);
  const plain = disposition && /filename="?([^";]+)"?/i.exec(disposition);
  let name = fallback;
  try {
    if (extended) name = decodeURIComponent(extended[1]);
    else if (plain) name = plain[1];
  } catch {
    // Испорченное имя — остаётся запасное.
  }
  return name.replace(/[/\\:*?"<>|]+/g, '_').trim() || fallback;
}
