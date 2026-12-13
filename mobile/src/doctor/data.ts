import { useQuery } from '@tanstack/react-query';
import { randomUUID } from 'expo-crypto';
import { useLocalSearchParams } from 'expo-router';
import { createContext, useContext, useRef, useState } from 'react';

import { api, unwrap } from '@/api/client';
import { ApiError, NetworkError } from '@/api/errors';
import { scopeOf } from '@/patient/data';
import { listContexts, useSession } from '@/session/store';

import type { Appointment, Protocol } from './model';

export function useDoctorAccess() {
  const session = useSession();
  const options = session.status === 'signedIn'
    ? listContexts(session.access).filter(o => o.role === 'doctor') : [];
  const current = session.status === 'signedIn' ? session.context : null;
  const place = options.find(o => o.branchId === current?.branchId && o.clinicId === current?.clinicId);
  if (!place || current?.role !== 'doctor') return null;
  const { scope, headers } = scopeOf(place);
  return {
    options, place, header: headers, scope,
    can: (feature: string) => place.branch.features.includes(feature),
    key: ['doctor', scope] as const,
  };
}

export type Doctor = NonNullable<ReturnType<typeof useDoctorAccess>>;
export const DoctorContext = createContext<Doctor | null>(null);

export function useDoctor() {
  const doctor = useContext(DoctorContext);
  if (!doctor) throw Error('doctor_context_required');
  return doctor;
}

export function useSchedule(d: Doctor, date: string) {
  return useQuery({
    queryKey: [...d.key, 'schedule', date],
    enabled: d.can('schedule') && !!date,
    queryFn: () => unwrap(api.GET('/api/v1/doctor/schedule', {
      params: { header: d.header, query: { date } },
    })),
  });
}

export type Visit = Appointment & { visit_id: string; patient_id: string };

export function useVisit(d: Doctor) {
  const { date, visitId } = useLocalSearchParams<{ date: string; visitId: string }>();
  const schedule = useSchedule(d, date);
  const visit = schedule.data?.find((a): a is Visit =>
    !!a.patient_id && !!a.visit_id && a.visit_id === visitId && a.status !== 'free');
  return { schedule, visit, date };
}

export function useChart(d: Doctor, patient_id: string) {
  return useQuery({
    queryKey: [...d.key, 'chart', patient_id],
    enabled: d.can('chart') && !!patient_id,
    queryFn: () => unwrap(api.GET('/api/v1/doctor/patients/{patient_id}/chart', {
      params: { header: d.header, path: { patient_id } },
    })),
  });
}

export function useTemplates(d: Doctor) {
  return useQuery({
    queryKey: [...d.key, 'templates'],
    enabled: d.can('protocols'),
    queryFn: () => unwrap(api.GET('/api/v1/doctor/templates', { params: { header: d.header } })),
  });
}

export async function readProtocol(d: Doctor, visit_id: string): Promise<Protocol | null> {
  try {
    return await unwrap(api.GET('/api/v1/doctor/visits/{visit_id}/protocol', {
      params: { header: d.header, path: { visit_id } },
    }));
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

// Keep the exact payload and key in memory until an uncertain action is reconciled.
type Operation = (key: string, checking: boolean) => Promise<void>;

export function useDoctorAction() {
  const lock = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const [pending, setPending] = useState<{ run: Operation; key: string }>();
  async function execute(run: Operation, key = randomUUID(), checking = false) {
    if (lock.current || (pending && !checking)) return;
    lock.current = true;
    setBusy(true);
    setError(undefined);
    try {
      await run(key, checking);
      setPending(undefined);
    } catch (e) {
      const uncertain = e instanceof NetworkError || (e instanceof ApiError && e.status >= 500);
      setPending(uncertain ? { run, key } : undefined);
      setError(e);
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return {
    busy, error, locked: busy || !!pending, execute,
    retry: pending ? () => execute(pending.run, pending.key, true) : undefined,
    clear: () => setError(undefined),
  };
}
