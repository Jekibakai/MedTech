import type { components } from '@/api/schema';

// 6.5: ряды и сопоставимость считает шлюз (GET /patient/analyses/series). Здесь — только
// перевод строковых чисел отчёта в координаты графика и начало периода.
export type LabSeries = components['schemas']['LabSeries'];
export type LabPoint = components['schemas']['LabPoint'];
export type LabUnmatched = components['schemas']['LabUnmatched'];
export type LabExplanation = components['schemas']['LabExplanation'];

/** «0,8» и «12.5» из отчёта → число для оси; текст на экране остаётся как в отчёте. */
export function toNumber(text: string) {
  const raw = text.trim();
  if (!/^[+-]?\d+([.,]\d+)?$/.test(raw)) return null;
  return Number(raw.replace(',', '.'));
}

export type Plotted = LabPoint & { y: number; lowY: number; highY: number };

/** Точки, у которых все три числа читаются; остальные на графике не рисуются. */
export function plotted(points: LabPoint[]): Plotted[] {
  return points.flatMap(p => {
    const [y, lowY, highY] = [p.value, p.low, p.high].map(toNumber);
    return y === null || lowY === null || highY === null ? [] : [{ ...p, y, lowY, highY }];
  });
}

/** Начало периода «последние N дней» (включительно), YYYY-MM-DD; 0 — весь период. */
export function periodStart(days: number, today: Date) {
  if (!days) return undefined;
  const start = new Date(Date.UTC(today.getFullYear(), today.getMonth(), today.getDate() - days + 1));
  return start.toISOString().slice(0, 10);
}
