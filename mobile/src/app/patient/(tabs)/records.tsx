import { useTranslation } from 'react-i18next';

import { usePatient } from '@/patient/data';
import { LinkCard, Sections } from '@/patient/ui';
import { AppText, Screen } from '@/ui/components';

/** Медкарта: визиты, история, анализы, документы, медиа, бонусы и платежи пациента. */
export default function Records() {
  const { t } = useTranslation();
  const patient = usePatient();
  return (
    <Screen>
      <AppText variant="title">{t('patientTabs.records')}</AppText>
      <LinkCard icon="people-outline" title={t('extra.recordsSelf')} href="/patient/family">
        <AppText variant="caption" muted>{t('extra.family')}</AppText>
      </LinkCard>
      <Sections patient={patient} />
    </Screen>
  );
}
