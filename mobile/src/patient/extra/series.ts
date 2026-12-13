export type Measurement = {
  id: string;
  name: string;
  method: string;
  unit: string;
  date: string;
  value: number;
  low: number;
  high: number;
  documentId?: string;
};

export function comparable(rows: Measurement[]) {
  const groups = new Map<string, Measurement[]>();
  for (const row of rows) {
    const fields = [row.name, row.method, row.unit].map(s => s.trim());
    if (fields.some(s => !s) || ![row.value, row.low, row.high, Date.parse(row.date)].every(Number.isFinite)
      || row.low > row.high) continue;
    const key = JSON.stringify(fields);
    const series = groups.get(key) ?? [];
    series.push(row);
    groups.set(key, series);
  }
  return [...groups.values()].map(group => group.sort((a, b) => Date.parse(a.date) - Date.parse(b.date)));
}

export function forPeriod(group: Measurement[], days: number, end: string) {
  const until = Date.parse(end);
  return group.filter(row => {
    const age = until - Date.parse(row.date);
    return age >= 0 && (!days || age < days * 86400000);
  });
}

export function difference(row: Measurement) {
  if (row.value > row.high) return { key: 'higher', diff: row.value - row.high } as const;
  if (row.value < row.low) return { key: 'lower', diff: row.low - row.value } as const;
  return { key: 'within', diff: 0 } as const;
}

// Набор ТЗ для отдельного демонстрационного режима. Текст Analysis.result не парсим.
export function sampleReports(unit: string): Measurement[] {
  return [
    { id: 'x1', name: 'X', method: 'A', unit, date: '2026-08-10', value: 14, low: 6, high: 11 },
    { id: 'x2', name: 'X', method: 'A', unit, date: '2026-10-20', value: 18, low: 6, high: 11 },
    { id: 'x3', name: 'X', method: 'A', unit, date: '2026-11-20', value: 15, low: 6, high: 10 },
    { id: 'x4', name: 'X', method: 'A', unit, date: '2026-12-22', value: 12, low: 6, high: 10 },
    { id: 'x5', name: 'X', method: 'B', unit, date: '2026-12-08', value: 8, low: 5, high: 9 },
    { id: 'y1', name: 'Y', method: 'A', unit, date: '2026-11-28', value: 4, low: 5, high: 8 },
    { id: 'y2', name: 'Y', method: 'A', unit, date: '2026-12-21', value: 6, low: 5, high: 8 },
  ];
}
