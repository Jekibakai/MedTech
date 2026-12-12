/** Проверки ввода на устройстве. Окончательно данные проверяет шлюз и МИС. */

const E164 = /^\+[1-9][0-9]{7,14}$/;

/**
 * Номер WhatsApp в формате контракта (+77001234567).
 * Принимает привычные варианты записи: 8 700 123 45 67, +7 (700) 123-45-67, 7001234567.
 */
export function normalizePhone(input: string): string | null {
  let digits = input.replace(/\D/g, '');
  if (digits.length === 10 && digits.startsWith('7')) digits = `7${digits}`;
  else if (digits.length === 11 && digits.startsWith('8')) digits = `7${digits.slice(1)}`;
  const phone = `+${digits}`;
  return E164.test(phone) ? phone : null;
}

const IIN_WEIGHTS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11];
const IIN_WEIGHTS_RETRY = [3, 4, 5, 6, 7, 8, 9, 10, 11, 1, 2];

/** ИИН Казахстана: 12 цифр, последняя — контрольный разряд (два прохода весов по модулю 11). */
export function isValidIin(iin: string): boolean {
  if (!/^[0-9]{12}$/.test(iin)) return false;
  const digits = [...iin].map(Number);
  const checksum = (weights: number[]) =>
    weights.reduce((sum, weight, index) => sum + weight * digits[index], 0) % 11;
  let control = checksum(IIN_WEIGHTS);
  if (control === 10) control = checksum(IIN_WEIGHTS_RETRY);
  return control !== 10 && control === digits[11];
}

export function isValidEmail(input: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(input);
}
