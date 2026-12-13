import { Ionicons } from '@expo/vector-icons';
import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import { contextHeaders, usePatient } from '@/patient/data';
import { childAge, type FamilyMember } from '@/patient/extra/care';
import { Badge, LinkCard, QueryState } from '@/patient/ui';
import { switchContext } from '@/session/actions';
import { type SelectedContext, listContexts, useSession } from '@/session/store';
import { AppText, Card, Notice, Screen } from '@/ui/components';
import { errorText } from '@/ui/errorText';
import { colors } from '@/ui/theme';

/**
 * Семейный кабинет (6.7): «Я» и дети, на которых у пациента подтверждены права представителя.
 * Выбор профиля ребёнка — новый контекст: сервер проверяет связь и права ребёнка, кэш очищается,
 * все экраны работают от имени ребёнка, а в шапке видно, чьи данные открыты.
 */
export default function Family() {
  const { t } = useTranslation();
  const session = useSession();
  const patient = usePatient();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const own = session.status === 'signedIn'
    ? listContexts(session.access).find(o => o.role === 'patient')
    : undefined;
  // Список детей — всегда от своего имени и в своём контексте (с X-Patient-Id сервер даст 403).
  const family = useQuery({
    queryKey: ['patient', 'family', own?.clinicId, own?.branchId],
    queryFn: () => unwrap(api.GET('/api/v1/patient/family', { params: { header: contextHeaders(own!) } })),
    enabled: own !== undefined,
  });
  if (!own) return <Notice text={t('patient.noAccess')} />;

  async function choose(id: string, next: SelectedContext) {
    setBusy(id);
    setError(null);
    try {
      await switchContext(next);
      router.replace('/patient');
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(null);
    }
  }
  const self = !patient.context.child;
  return (
    <Screen>
      <AppText variant="subtitle">{t('extra.switch')}</AppText>
      {error != null && <Notice tone="error" text={errorText(error, t)} />}
      <LinkCard icon="person-circle-outline" title={t('extra.self')}
        onPress={() => !self && void choose('self', { role: own.role, clinicId: own.clinicId, branchId: own.branchId })}>
        {self && <Badge text={t('extra.current')} />}
      </LinkCard>
      <QueryState query={family} empty={t('extra.familyUnavailable')} isEmpty={items => !items.length}>
        {items => items.map(member => (
          <Member key={member.id} member={member} busy={busy} current={patient.context.child?.id}
            choose={choose} />
        ))}
      </QueryState>
    </Screen>
  );
}

function Member({ member, busy, current, choose }: {
  member: FamilyMember;
  busy: string | null;
  current?: string;
  choose: (id: string, next: SelectedContext) => Promise<void>;
}) {
  const { t } = useTranslation();
  const label = t('extra.childLabel', { name: member.name, age: childAge(member.birth_year, new Date()) });
  if (!member.verified) {
    return (
      <Card>
        <AppText muted>{label}</AppText>
        <AppText muted>{t('extra.pendingRights')}</AppText>
      </Card>
    );
  }
  return (
    <Card style={{ borderColor: colors.primary }}>
      <Ionicons name="people-circle-outline" size={32} color={colors.primary} />
      <AppText variant="subtitle">{label}</AppText>
      {current === member.id && <Badge text={t('extra.current')} />}
      <AppText muted>{t('extra.whoseData', { name: member.name })}</AppText>
      {member.clinics.flatMap(clinic => clinic.branches.map(branch => {
        const id = `${member.id}/${branch.id}`;
        return (
          <LinkCard key={id} icon="business-outline" title={`${clinic.name} · ${branch.name}`}
            onPress={() => busy === null && void choose(id, {
              role: 'patient',
              clinicId: clinic.id,
              branchId: branch.id,
              child: {
                id: member.id,
                name: member.name,
                birthYear: member.birth_year,
                clinicName: clinic.name,
                branch: { id: branch.id, clinic_id: clinic.id, name: branch.name, address: branch.address, features: branch.features },
              },
            })}>
            <AppText muted>{branch.address}</AppText>
          </LinkCard>
        );
      }))}
    </Card>
  );
}
