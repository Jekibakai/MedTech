import { skipToken, useQuery, useQueryClient } from '@tanstack/react-query';

import { usePatient } from '@/patient/data';

// Не сохраняем данные демонстрационных сценариев на диск.
// Кэш очищается вместе с сессией. Ключи не пересекаются с запросами МИС.
export function useDemoState<T>(id: string, initial: T) {
  const client = useQueryClient();
  const { scope } = usePatient();
  const queryKey = ['patient-demo', scope, id];
  const { data } = useQuery<T>({
    queryKey, initialData: () => initial, queryFn: skipToken, gcTime: Infinity,
  });
  const set = (value: T) => client.setQueryData<T>(queryKey, value);
  return [data ?? initial, set] as const;
}

export const demoOrder = { date: '2026-12-16', due: '2026-12-23' };
