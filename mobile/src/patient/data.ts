import { type QueryKey, useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';

import { api, unwrap } from '@/api/client';
import type { components } from '@/api/schema';
import { type ContextOption, type SelectedContext, listContexts, useSession } from '@/session/store';

type Schemas = components['schemas'];
export type Visit = Schemas['Visit'];
export type Slot = Schemas['Slot'];
export type Entry = Schemas['Entry'];
export type Analysis = Schemas['Analysis'];
export type Doc = Schemas['Document'];
export type Bonuses = Schemas['Bonuses'];
export type Payment = Schemas['Payment'];

/** Заголовки контекста — по контракту обязательны в каждом методе пациента. */
export function contextHeaders(context: SelectedContext) {
  return { 'X-Role': context.role, 'X-Clinic-Id': context.clinicId, 'X-Branch-Id': context.branchId };
}

/** Контекст запросов: заголовки и ключ кэша. Смена клиники/филиала — новые запросы, права проверяет сервер. */
export type Scope = { scope: string; headers: ReturnType<typeof contextHeaders> };

export function scopeOf(context: SelectedContext): Scope {
  return {
    // Ребёнок — отдельный ключ кэша: его данные не смешиваются с данными родителя.
    scope: `${context.role}:${context.clinicId}:${context.branchId}:${context.child?.id ?? 'self'}`,
    headers: contextHeaders(context),
  };
}

export type Place = { clinic: string | null; branch: string | null; address: string | null };

/**
 * Текущий контекст пациента и справочник названий клиник/филиалов из его прав.
 * Списки МИС приходят с clinic_id/branch_id — подписи берём отсюда, а не из своей копии данных.
 */
export function usePatient() {
  const session = useSession();
  if (session.status !== 'signedIn' || !session.context) {
    throw new Error('Кабинет пациента открыт без выбранного контекста');
  }
  const { access, context } = session;
  const options = useMemo(
    () =>
      context.child
        ? [childOption(context.child)]
        : listContexts(access).filter((option) => option.role === 'patient'),
    [access, context.child],
  );
  const place = useMemo(() => {
    const byBranch = new Map(options.map((o) => [`${o.clinicId}/${o.branchId}`, o]));
    const clinicName = new Map(options.map((o) => [o.clinicId, o.clinicName]));
    return (clinicId: string, branchId?: string | null): Place => {
      const option = branchId ? byBranch.get(`${clinicId}/${branchId}`) : undefined;
      return {
        clinic: clinicName.get(clinicId) ?? null,
        branch: option?.branch.name ?? null,
        address: option?.branch.address ?? null,
      };
    };
  }, [options]);
  const current = options.find(
    (o) => o.clinicId === context.clinicId && o.branchId === context.branchId,
  );
  return {
    context,
    ...scopeOf(context),
    options,
    current,
    place,
    has: (feature: string) => current?.branch.features.includes(feature) ?? false,
  };
}

export type PatientScope = ReturnType<typeof usePatient>;

/** Профиль ребёнка открыт в одном филиале: только он и его функции (∩ права представителя). */
function childOption(child: NonNullable<SelectedContext['child']>): ContextOption {
  return {
    role: 'patient',
    clinicId: child.branch.clinic_id,
    branchId: child.branch.id,
    clinicName: child.clinicName,
    branch: child.branch,
    child,
  };
}

/** Клиники пациента: по одному контексту на клинику (первый филиал с нужной функцией). */
export function clinicsWith(options: ContextOption[], feature: string): ContextOption[] {
  const seen = new Set<string>();
  return options.filter((o) => {
    if (seen.has(o.clinicId) || !o.branch.features.includes(feature)) return false;
    seen.add(o.clinicId);
    return true;
  });
}

function usePatientQuery<T>(p: Scope, key: QueryKey, fn: () => Promise<T>, enabled = true) {
  return useQuery({ queryKey: ['patient', p.scope, ...key], queryFn: fn, enabled });
}

/** Услуги филиала (со специальностью и ценой из МИС). */
export function useServices(scope: Scope | null, q?: string) {
  return useQuery({
    queryKey: ['patient', scope?.scope, 'services', q],
    enabled: scope !== null,
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/patient/services', { params: { header: scope!.headers, query: { q } } }),
      ),
  });
}

/** Специальность врача по услуге визита — из справочника услуг МИС того же филиала, если он доступен. */
export function useSpecialty(p: PatientScope, slot: Slot | undefined): string | null {
  const option = slot
    ? p.options.find((o) => o.clinicId === slot.clinic_id && o.branchId === slot.branch_id)
    : undefined;
  const services = useServices(option ? scopeOf(option) : null);
  return services.data?.find((s) => s.id === slot?.service_id)?.specialty ?? null;
}

export function useHome(p: PatientScope) {
  return usePatientQuery(p, ['home'], () =>
    unwrap(api.GET('/api/v1/patient/home', { params: { header: p.headers } })),
  );
}

export function useVisits(p: PatientScope, status?: string) {
  return usePatientQuery(p, ['visits', status ?? 'all'], () =>
    unwrap(api.GET('/api/v1/patient/visits', { params: { header: p.headers, query: { status } } })),
  );
}

export function fetchVisit(p: Scope, visitId: string) {
  return unwrap(
    api.GET('/api/v1/patient/visits/{visit_id}', {
      params: { header: p.headers, path: { visit_id: visitId } },
    }),
  );
}

export function useVisit(p: PatientScope, visitId: string) {
  return usePatientQuery(p, ['visit', visitId], () => fetchVisit(p, visitId));
}

export function useHistory(p: PatientScope, visitId?: string) {
  return usePatientQuery(p, ['history', visitId ?? 'all'], () =>
    unwrap(
      api.GET('/api/v1/patient/history', {
        params: { header: p.headers, query: { visit_id: visitId } },
      }),
    ),
  );
}

export function useAnalyses(p: PatientScope) {
  return usePatientQuery(p, ['analyses'], () =>
    unwrap(api.GET('/api/v1/patient/analyses', { params: { header: p.headers } })),
  );
}

export function useDocuments(p: PatientScope, enabled = true) {
  return usePatientQuery(
    p,
    ['documents'],
    () => unwrap(api.GET('/api/v1/patient/documents', { params: { header: p.headers } })),
    enabled,
  );
}

export function usePayments(p: PatientScope, enabled = true) {
  return usePatientQuery(
    p,
    ['payments'],
    () => unwrap(api.GET('/api/v1/patient/payments', { params: { header: p.headers } })),
    enabled,
  );
}

/** Бонусы конкретной клиники: запрос уходит с её контекстом, права проверяет сервер. */
export function useClinicBonuses(clinic: SelectedContext) {
  return useQuery({
    queryKey: ['patient', 'bonuses', clinic.clinicId, clinic.branchId],
    queryFn: () =>
      unwrap(api.GET('/api/v1/patient/bonuses', { params: { header: contextHeaders(clinic) } })),
  });
}

/** Медиа исследований (фото/видео, например УЗИ) — документы с типом image/* или video/*. */
export function isMedia(doc: Doc): boolean {
  return doc.media_type.startsWith('image/') || doc.media_type.startsWith('video/');
}

export { isUpcoming } from './extra/guards';
