import { Ionicons } from '@expo/vector-icons';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { PATIENT_DEMO } from '@/config';
import { formatDate, formatDateTime } from '@/domain/format';
import { allowedChild, sampleChildren, type Child } from '@/patient/extra/family';
import { Badge, Chips, LinkCard } from '@/patient/ui';
import { AppText, Button, Card, Notice, Screen } from '@/ui/components';
import { colors } from '@/ui/theme';

export default function Family() {
  const { t } = useTranslation();
  const [selected, setSelected] = useState('self');
  const profiles = PATIENT_DEMO ? sampleChildren : [];
  const child = allowedChild(profiles, selected);
  return (
    <Screen>
      <AppText variant="subtitle">{t('extra.switch')}</AppText>
      <Chips label={t('extra.switch')} value={selected} onChange={setSelected}
        options={[{ value: 'self', label: t('extra.self') }, ...profiles.filter(p => p.verified)
          .map(p => ({ value: p.id, label: t(`extra.${p.name}`) }))]} />
      {child ? (
        <ChildProfile key={child.id} child={child} back={() => setSelected('self')} />
      ) : (
        <>
          <LinkCard icon="calendar-outline" title={t('extra.bookSelf')} href="/patient/booking" />
          <LinkCard icon="document-text-outline" title={t('extra.recordsSelf')} href="/patient/records" />
          <Notice text={t(PATIENT_DEMO ? 'extra.sampleData' : 'extra.familyUnavailable')} />
          {profiles.filter(p => !p.verified).map(p => (
            <Card key={p.id}>
              <AppText muted>{t(`extra.${p.name}`)}</AppText>
              <AppText muted>{t('extra.pendingRights')}</AppText>
            </Card>
          ))}
        </>
      )}
    </Screen>
  );
}

function ChildProfile({ child, back }: { child: Child; back: () => void }) {
  const { t } = useTranslation();
  const [view, setView] = useState<'menu' | 'booking' | 'record' | 'document'>('menu');
  const [slot, setSlot] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const name = t(`extra.${child.name}`);
  const booking = t('extra.childBooking', { name });
  const record = t('extra.childRecords', { name });
  if (!PATIENT_DEMO || !child.verified) return <Notice text={t('extra.pendingRights')} />;
  return (
    <>
      <Card glow style={{ borderColor: colors.primary }}>
        <Ionicons name="people-circle-outline" size={36} color={colors.primary} />
        <AppText variant="title">{view === 'menu' ? name : view === 'booking' ? booking : record}</AppText>
        <Badge text={t('extra.granted')} />
      </Card>
      <Notice text={t('extra.sampleData')} />
      {view === 'menu' && (
        <>
          <LinkCard icon="calendar-outline" title={booking} onPress={() => setView('booking')} />
          <LinkCard icon="document-text-outline" title={record} onPress={() => setView('record')} />
        </>
      )}
      {view === 'booking' && (
        <Card>
          <AppText variant="subtitle">{t('extra.childVisit')}</AppText>
          <AppText>{t('extra.clinicA')}</AppText>
          {confirmed ? (
            <Notice text={t('extra.demoVisit')} />
          ) : (
            <Chips label={t('booking.time')} value={slot} onChange={setSlot}
              options={['2026-12-18T09:30', '2026-12-18T14:30'].map(value => ({ value, label: formatDateTime(value) }))} />
          )}
          {slot && <AppText variant="subtitle">{booking} · {formatDateTime(slot)}</AppText>}
          {!confirmed && <Button title={t('extra.demoConfirm')} disabled={!slot} onPress={() => setConfirmed(true)} />}
        </Card>
      )}
      {view === 'record' && (
        <LinkCard icon="document-outline" title={t('extra.childDoc')} onPress={() => setView('document')}>
          <AppText>{t('extra.clinicA')} · {formatDate('2026-12-05')}</AppText>
        </LinkCard>
      )}
      {view === 'document' && (
        <Card>
          <AppText variant="subtitle">{t('extra.childDoc')}</AppText>
          <AppText>{t('extra.clinicA')} · {formatDate('2026-12-05')}</AppText>
          <AppText>{t('extra.childNote')}</AppText>
        </Card>
      )}
      {view !== 'menu' && <Button title={t('common.back')} variant="secondary"
        onPress={() => setView(view === 'document' ? 'record' : 'menu')} />}
      <Button title={t('extra.backSelf')} onPress={back} />
    </>
  );
}
