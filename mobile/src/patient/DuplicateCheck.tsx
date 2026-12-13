import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { api, unwrap } from '@/api/client';
import { formatDateTime, formatMoney } from '@/domain/format';
import { type Scope } from '@/patient/data';
import { AppText, Button, Card, Notice } from '@/ui/components';

export function useDuplicateCheck(scope: Scope | null, slot: string, wide: boolean, enabled: boolean, moving?: string) {
  const [accepted, setAccepted] = useState('');
  const result = useQuery({
    queryKey: ['patient', scope?.scope, 'similar', slot, wide],
    queryFn: () => unwrap(api.POST('/api/v1/patient/planner/check', {
      params: { header: scope!.headers }, body: { slot_id: slot, cross_clinic: wide },
    })),
    enabled: !!scope && enabled && !!slot,
    retry: false,
    gcTime: 0,
  });
  const warnings = (result.data?.warnings ?? []).filter(w => w.visit_id !== moving);
  const fingerprint = JSON.stringify([scope?.scope, slot, moving, warnings]);
  const overlap = warnings.some(w => w.overlap);
  const approved = !warnings.length || accepted === fingerprint;
  return {
    result, warnings, overlap, approved, accept: () => setAccepted(fingerprint),
    ready: result.isSuccess && !result.isFetching && !overlap && approved,
  };
}

export function DuplicateCheck({ check, move, dismiss, moving }: {
  check: ReturnType<typeof useDuplicateCheck>;
  move: (id: string) => void;
  dismiss: () => void;
  moving?: boolean;
}) {
  const { i18n } = useTranslation();
  const tr = (ru: string, kk: string) => i18n.language.startsWith('kk') ? kk : ru;
  const { result, warnings, overlap, approved } = check;
  if (result.isError) return <Card>
    <Notice tone="error" text={tr('Не удалось проверить другие визиты.', 'Басқа қабылдауларды тексеру мүмкін болмады.')} />
    <Button title={tr('Повторить проверку', 'Қайта тексеру')} onPress={() => void result.refetch()} />
  </Card>;
  if (result.isPending) return <AppText muted>{tr('Проверяем расписание…', 'Кестені тексерудеміз…')}</AppText>;
  return <>
    {result.data.scope === 'clinic' && <AppText muted>{tr('Проверены визиты только этой клиники.', 'Тек осы емханадағы қабылдаулар тексерілді.')}</AppText>}
    {warnings.length > 0 && <Card>
      <AppText variant="subtitle">{overlap ? tr('Время пересекается с другим визитом', 'Уақыт басқа қабылдаумен сәйкес келеді') :
        tr('У вас уже есть похожая запись', 'Сізде ұқсас жазылу бар')}</AppText>
      {warnings.map(w => <Card key={w.visit_id}>
        <AppText>{formatDateTime(w.start)} · {w.service}</AppText>
        <AppText>{w.doctor} · {w.clinic} · {w.branch} · {formatMoney(w.price)}</AppText>
        {w.match === 'name' && <AppText muted>{tr('Похожее название не гарантирует одинаковую услугу.', 'Атауы ұқсас қызметтер әртүрлі болуы мүмкін.')}</AppText>}
        {w.can_reschedule && !moving && !warnings.some(other => other !== w && other.overlap) &&
          <Button variant="secondary" title={tr('Перенести эту запись', 'Осы жазылуды ауыстыру')} onPress={() => move(w.visit_id)} />}
      </Card>)}
      <Button variant="secondary" title={tr('Оставить прежнюю запись', 'Бұрынғы жазылуды сақтау')} onPress={dismiss} />
      {!overlap && !approved && <Button title={moving ? tr('Продолжить перенос', 'Ауыстыруды жалғастыру') :
        tr('Записаться ещё раз', 'Тағы жазылу')} onPress={check.accept} />}
      {overlap && <Button title={tr('Выбрать другое время', 'Басқа уақыт таңдау')} onPress={() => router.back()} />}
    </Card>}
  </>;
}
