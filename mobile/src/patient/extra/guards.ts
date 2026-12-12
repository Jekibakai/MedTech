import type { Offer, Preview } from './schedule';
import type { Slot, Visit } from '../data';

/** Новая запись получает created, подтверждение клиникой может прийти позже. */
export function isUpcoming(visit: Visit, now = Date.now()): boolean {
  return (visit.status === 'created' || visit.status === 'confirmed') && Date.parse(visit.slot.start) > now;
}

export function earlier(visit: Visit, slot: Slot, now: number) {
  const old = visit.slot;
  return isUpcoming(visit, now) && visit.can_reschedule && old.id !== slot.id &&
    old.clinic_id === slot.clinic_id && old.branch_id === slot.branch_id &&
    old.service_id === slot.service_id && old.doctor_id === slot.doctor_id &&
    Date.parse(slot.start) > now && Date.parse(slot.start) < Date.parse(old.start);
}

export function priced(price: string | null) {
  return typeof price === 'string' && /^\d+(\.\d{1,2})?$/.test(price);
}

export function matchesOffer(offer: Offer, data: Preview) {
  const s = data.slot;
  return offer.slot_id === s.id && offer.clinic_id === s.clinic_id && offer.branch_id === s.branch_id &&
    offer.doctor === data.doctor && offer.service === data.service && offer.clinic === data.clinic &&
    (!offer.branch || offer.branch === data.branch) && offer.duration_minutes === s.duration_minutes &&
    s.start.slice(0, 10) === offer.date && s.start.slice(11, 16) === offer.time &&
    priced(offer.price) && priced(s.price) && Number(offer.price) === Number(s.price);
}

export function sameTerms(a: Preview, b: Preview) {
  return a.doctor === b.doctor && a.service === b.service && a.address === b.address &&
    a.clinic === b.clinic && a.branch === b.branch && a.slot.id === b.slot.id &&
    a.slot.clinic_id === b.slot.clinic_id && a.slot.branch_id === b.slot.branch_id &&
    a.slot.doctor_id === b.slot.doctor_id && a.slot.service_id === b.slot.service_id &&
    a.slot.start === b.slot.start && a.slot.duration_minutes === b.slot.duration_minutes &&
    a.slot.price === b.slot.price;
}
