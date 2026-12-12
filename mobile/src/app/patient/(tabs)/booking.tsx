import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useCallback, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, useWindowDimensions, View } from 'react-native';

import { api, unwrap } from '@/api/client';
import { formatMoney } from '@/domain/format';
import { type Slot, clinicsWith, scopeOf, usePatient, useServices } from '@/patient/data';
import { SlotPicker } from '@/patient/SlotPicker';
import { Chips, LinkCard, QueryState } from '@/patient/ui';
import { AppText, Button, Card, Field, Screen } from '@/ui/components';
import { spacing } from '@/ui/theme';

/**
 * 3.2 Запись: клиника → филиал → услуга → врач → дата → свободное время → подтверждение.
 * Все справочники и расписание — из МИС в выбранном контексте; своей копии нет.
 */
export default function BookingScreen() {
  const { t } = useTranslation();
  const patient = usePatient();
  const { width, fontScale } = useWindowDimensions();
  const wide = width / fontScale >= 880;
  const bookable = useMemo(
    () => patient.options.filter((o) => o.branch.features.includes('booking')),
    [patient.options],
  );
  const clinics = clinicsWith(bookable, 'booking');

  const [clinicId, setClinicId] = useState(patient.context.clinicId);
  const branches = bookable.filter((o) => o.clinicId === clinicId);
  const [branchId, setBranchId] = useState(patient.context.branchId);
  const option = branches.find((o) => o.branchId === branchId) ?? branches[0];

  const [search, setSearch] = useState('');
  const [serviceId, setServiceId] = useState<string | null>(null);
  const [doctorId, setDoctorId] = useState<string | null>(null);
  const [slot, setSlot] = useState<Slot | null>(null);
  const onSelect = useCallback((s: Slot | null) => setSlot(s), []);

  const reset = (level: 'branch' | 'service' | 'doctor') => {
    if (level === 'branch') setServiceId(null);
    if (level !== 'doctor') setDoctorId(null);
    setSlot(null);
  };

  const scope = option ? scopeOf(option) : null;
  const query = search.trim() || undefined;

  const services = useServices(scope, query);

  const doctors = useQuery({
    queryKey: ['patient', scope?.scope, 'doctors', serviceId],
    enabled: scope !== null && serviceId !== null,
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/patient/doctors', {
          params: { header: scope!.headers, query: { service_id: serviceId! } },
        }),
      ),
  });

  if (!option || !scope) {
    return (
      <Screen>
        <AppText variant="title">{t('booking.title')}</AppText>
        <Card>
          <AppText muted>{t('booking.unavailable')}</AppText>
        </Card>
      </Screen>
    );
  }

  return (
    <Screen wide>
      <AppText variant="title">{t('booking.title')}</AppText>
      <View style={[styles.layout, wide && styles.columns]}>
        <View style={[styles.step, wide && styles.context]}>
          <LinkCard icon="people-outline" title={t('extra.bookSelf')} href="/patient/family">
            <AppText variant="caption" muted>{t('extra.family')}</AppText>
          </LinkCard>
          <AppText variant="subtitle">{t('booking.clinic')}</AppText>
          <Chips
            label={t('booking.clinic')}
            options={clinics.map((c) => ({ value: c.clinicId, label: c.clinicName }))}
            value={clinicId}
            onChange={(id) => {
              setClinicId(id);
              setBranchId(bookable.find((o) => o.clinicId === id)?.branchId ?? '');
              reset('branch');
            }}
          />

          <AppText variant="subtitle">{t('booking.branch')}</AppText>
          <Chips
            label={t('booking.branch')}
            options={branches.map((b) => ({ value: b.branchId, label: b.branch.name }))}
            value={option.branchId}
            onChange={(id) => {
              setBranchId(id);
              reset('branch');
            }}
          />
        </View>
        <View style={[styles.step, wide && styles.selection]}>
          <AppText variant="subtitle">{t('booking.service')}</AppText>
          <Field icon="search-outline" label={t('booking.search')} value={search} onChangeText={setSearch} returnKeyType="search" />
          <QueryState query={services} empty={t('booking.noServices')} isEmpty={(s) => s.length === 0}>
            {(items) => (
              <Chips
                label={t('booking.service')}
                options={items.map((s) => ({
                  value: s.id,
                  label: s.name,
                  detail: formatMoney(s.price) ?? t('booking.priceUnknown'),
                }))}
                value={serviceId}
                onChange={(id) => {
                  setServiceId(id);
                  reset('service');
                }}
              />
            )}
          </QueryState>

          {serviceId && (
            <>
              <AppText variant="subtitle">{t('booking.doctor')}</AppText>
              <QueryState query={doctors} empty={t('booking.noDoctors')} isEmpty={(d) => d.length === 0}>
                {(items) => (
                  <Chips
                    label={t('booking.doctor')}
                    options={items.map((d) => ({ value: d.id, label: d.name, detail: d.specialty }))}
                    value={doctorId}
                    onChange={(id) => {
                      setDoctorId(id);
                      reset('doctor');
                    }}
                  />
                )}
              </QueryState>
            </>
          )}

          {serviceId && doctorId && (
            <SlotPicker
              patient={scope}
              serviceId={serviceId}
              doctorId={doctorId}
              slotId={slot?.id ?? null}
              onSelect={onSelect}
            />
          )}

          <Button
            icon="arrow-forward-outline"
            title={t('booking.next')}
            disabled={!slot}
            onPress={() =>
              slot &&
              router.push({
                pathname: '/patient/booking/confirm',
                params: { slotId: slot.id, clinicId: option.clinicId, branchId: option.branchId },
              })
            }
          />
        </View>
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  layout: { gap: spacing.lg },
  columns: { flexDirection: 'row', gap: 48, marginTop: spacing.sm },
  step: { gap: spacing.md },
  context: { flex: 2, minWidth: 0 },
  selection: { flex: 3, minWidth: 0 },
});
