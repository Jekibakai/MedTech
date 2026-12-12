import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';

import { readProtocol, useDoctor, useTemplates, useVisit } from '@/doctor/data';
import { ProtocolEditor } from '@/doctor/ProtocolEditor';
import { Loading, Page } from '@/doctor/ui';
import { Notice } from '@/ui/components';

export default function ProtocolScreen() {
  const { t } = useTranslation();
  const d = useDoctor();
  const { schedule, visit } = useVisit(d);
  const templates = useTemplates(d);
  const protocol = useQuery({
    queryKey: [...d.key, 'protocol', visit?.visit_id],
    enabled: !!visit && d.can('protocols'),
    queryFn: () => readProtocol(d, visit!.visit_id),
    gcTime: 0,
    staleTime: Infinity,
  });
  if (!d.can('protocols') || !d.can('schedule')) return <Page><Notice text={t('common.accessDenied')} /></Page>;
  if (!schedule.isSuccess) return <Page><Loading query={schedule} /></Page>;
  if (!visit) return <Page><Notice text={t('doctor.changed')} /></Page>;
  if (!templates.isSuccess) return <Page><Loading query={templates} /></Page>;
  if (!protocol.isSuccess) return <Page><Loading query={protocol} /></Page>;
  if (!visit.prefill || visit.prefill.patient_id !== visit.patient_id ||
      (protocol.data && (protocol.data.visit_id !== visit.visit_id || protocol.data.prefill.patient_id !== visit.patient_id))) {
    return <Page><Notice text={t('doctor.changed')} tone="error" /></Page>;
  }
  return <ProtocolEditor key={visit.visit_id} visit={visit} templates={templates.data} initial={protocol.data} />;
}
