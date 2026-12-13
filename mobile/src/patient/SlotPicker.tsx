import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import { addDays, formatDate, formatTime, isoDate } from '@/domain/format';
import { AppText } from '@/ui/components';

import type { Scope, Slot } from './data';
import { Chips, QueryState } from './ui';

/** Окно поиска свободных дат. */
const SEARCH_DAYS = 30;

/**
 * Даты и свободное время врача по услуге — только из МИС, без своей копии расписания.
 * Используется в записи (3.2) и переносе (3.4); `refreshKey` перечитывает расписание после 409.
 */
export function SlotPicker({
  patient,
  serviceId,
  doctorId,
  slotId,
  onSelect,
  refreshKey = 0,
}: {
  patient: Scope;
  serviceId: string;
  doctorId: string;
  slotId: string | null;
  onSelect: (slot: Slot | null) => void;
  refreshKey?: number;
}) {
  const { t } = useTranslation();
  const [selectedDate, setDate] = useState<string | null>(null);
  const today = new Date();
  const range = { date_from: isoDate(today), date_to: isoDate(addDays(today, SEARCH_DAYS)) };

  const dates = useQuery({
    queryKey: ['patient', patient.scope, 'dates', serviceId, doctorId, range.date_from, refreshKey],
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/patient/dates', {
          params: {
            header: patient.headers,
            query: { service_id: serviceId, doctor_id: doctorId, ...range },
          },
        }),
      ),
  });

  const date = selectedDate && dates.data?.includes(selectedDate) ? selectedDate : null;
  const slots = useQuery({
    queryKey: ['patient', patient.scope, 'slots', serviceId, doctorId, date, refreshKey],
    enabled: date !== null,
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/patient/slots', {
          params: {
            header: patient.headers,
            query: { service_id: serviceId, doctor_id: doctorId, date: date! },
          },
        }),
      ),
  });

  // При обновлении расписания сбрасываем также слот исчезнувшей даты.
  useEffect(() => {
    if (!slotId || !dates.data) return;
    if (!date || (slots.data && !slots.data.some((s) => s.id === slotId))) onSelect(null);
  }, [slotId, dates.data, date, slots.data, onSelect]);

  return (
    <>
      <AppText variant="subtitle">{t('booking.date')}</AppText>
      <QueryState query={dates} empty={t('booking.noDates')} isEmpty={(d) => d.length === 0}>
        {(items) => (
          <Chips
            label={t('booking.date')}
            options={items.map((d) => ({ value: d, label: formatDate(d) ?? d }))}
            value={date}
            onChange={(d) => {
              setDate(d);
              onSelect(null);
            }}
          />
        )}
      </QueryState>

      {date && (
        <>
          <AppText variant="subtitle">{t('booking.time')}</AppText>
          <QueryState query={slots} empty={t('booking.noSlots')} isEmpty={(s) => s.length === 0}>
            {(items) => (
              <Chips
                label={t('booking.time')}
                options={items.map((s) => ({ value: s.id, label: formatTime(s.start) }))}
                value={slotId}
                onChange={(id) => onSelect(items.find((s) => s.id === id) ?? null)}
              />
            )}
          </QueryState>
        </>
      )}
    </>
  );
}
