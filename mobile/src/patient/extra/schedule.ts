import { api, unwrap } from '@/api/client';
import type { components } from '@/api/schema';
import { contextHeaders } from '@/patient/data';
import type { ContextOption } from '@/session/store';

export type Preview = components['schemas']['BookingPreview'];
export type Offer = components['schemas']['Offer'];

export function preview(option: ContextOption, id: string) {
  return unwrap(api.GET('/api/v1/patient/slots/{slot_id}', {
    params: { header: contextHeaders(option), path: { slot_id: id } },
  }));
}

export function times(option: ContextOption, service_id: string, doctor_id: string, date: string) {
  return unwrap(api.GET('/api/v1/patient/slots', {
    params: { header: contextHeaders(option), query: { service_id, doctor_id, date } },
  }));
}

export function dates(option: ContextOption, service_id: string, doctor_id: string, date_from: string, date_to: string) {
  return unwrap(api.GET('/api/v1/patient/dates', {
    params: { header: contextHeaders(option), query: { service_id, doctor_id, date_from, date_to } },
  }));
}

export async function providers(option: ContextOption, q: string) {
  const header = contextHeaders(option);
  const services = await unwrap(api.GET('/api/v1/patient/services', { params: { header, query: { q } } }));
  const groups = await Promise.all(services.map(async service => {
    const doctors = await unwrap(api.GET('/api/v1/patient/doctors', {
      params: { header, query: { service_id: service.id } },
    }));
    return doctors.map(doctor => ({ service, doctor, option }));
  }));
  return groups.flat();
}

// Только для двух примеров из ТЗ, пока /chat помечен x-planned.
export async function exampleOffers(options: ContextOption[]): Promise<Preview[]> {
  const groups = await Promise.all(options.filter(o => o.branch.features.includes('booking')).map(
    o => providers(o, 'терапевт'),
  ));
  const found = await Promise.all(groups.flat().map(async ({ option, service, doctor }) => {
    const slots = await times(option, service.id, doctor.id, '2026-12-16');
    const first = slots.filter(s => s.start.slice(11, 16) < '12:00').sort((a, b) => a.start.localeCompare(b.start))[0];
    return first ? preview(option, first.id) : null;
  }));
  return found.filter(p => p !== null);
}
