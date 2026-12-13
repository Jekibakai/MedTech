import { useQuery } from '@tanstack/react-query';
import { router } from 'expo-router';
import { type ComponentRef, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { api, unwrap } from '@/api/client';
import { ApiError } from '@/api/errors';
import type { components } from '@/api/schema';
import { MOCK_API_URL, PATIENT_DEMO } from '@/config';
import { formatDateTime, formatMoney } from '@/domain/format';
import { currentLanguage } from '@/i18n';
import { usePatient } from '@/patient/data';
import { matchesOffer, priced } from '@/patient/extra/guards';
import { exampleOffers, preview, type Offer, type Preview } from '@/patient/extra/schedule';
import { QueryState } from '@/patient/ui';
import { AppText, Button, Card, Field, LanguageSwitch, Notice } from '@/ui/components';
import { errorText } from '@/ui/errorText';
import { colors, spacing } from '@/ui/theme';

type Messages = components['schemas']['ChatRequest']['messages'];

export default function Chat() {
  const { t } = useTranslation();
  const patient = usePatient();
  const [messages, setMessages] = useState<Messages>([]);
  const [offers, setOffers] = useState<Offer[]>([]);
  const [examples, setExamples] = useState<Preview[]>();
  const [draft, setDraft] = useState('');
  const [error, setError] = useState('');
  const [handoff, setHandoff] = useState(false);
  const [sending, setSending] = useState(false);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  const insets = useSafeAreaInsets();

  async function send(text: string, admin = false) {
    if (!text || sending || handoff) return;
    const history: Messages = [...messages, { sender_type: 'patient', text }];
    setError('');
    setSending(true);
    setOffers([]);
    setExamples(undefined);
    try {
      const example = (['ru', 'kk'] as const).find(lng =>
        text.toLowerCase().replace(/[.!?]+$/, '') === t('extra.sample', { lng }).toLowerCase());
      const reply = await unwrap(api.POST('/api/v1/chat', {
        params: { header: patient.headers }, body: { language: example ?? currentLanguage(), messages: history },
      })).catch(e => {
        if (PATIENT_DEMO && example && e instanceof ApiError && e.status === 404) return null;
        throw e;
      });
      if (PATIENT_DEMO && example && (!reply || MOCK_API_URL)) {
        setExamples(await exampleOffers(patient.options));
        setMessages([...history, { sender_type: 'ai', text: t('extra.demoChat') }]);
      } else if (reply) {
        const transferred = !!reply.handoff_reason && !MOCK_API_URL;
        setMessages([...history, { sender_type: 'ai', text: reply.reply }]);
        setHandoff(transferred);
        if (!transferred) setOffers(reply.offers);
        if (admin && !transferred) setError(t('extra.noAdmin'));
      }
      if (!admin) setDraft('');
    } catch (e) {
      setError(admin ? t('extra.noAdmin') : e instanceof ApiError && e.status === 404
        ? t('extra.chatOffline') : errorText(e, t));
      if (!admin) setDraft(text);
    } finally {
      setSending(false);
    }
  }

  if (!patient.has('chat')) return <Notice text={t('patient.noAccess')} />;
  return (
    <KeyboardAvoidingView style={styles.fill} behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      keyboardVerticalOffset={insets.top + 48}>
      <ScrollView ref={scroll} contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled"
        onContentSizeChange={() => scroll.current?.scrollToEnd({ animated: true })}>
        <LanguageSwitch />
        {MOCK_API_URL && <Notice text={t('extra.mockChat')} />}
        <Card style={styles.theirs}><AppText>{t('extra.ask')}</AppText></Card>
        {!messages.length && <Button variant="secondary" title={t('extra.sample')} disabled={sending}
          onPress={() => send(t('extra.sample'))} />}
        {messages.map((m, i) => (
          <Card key={i} style={m.sender_type === 'patient' ? styles.mine : styles.theirs}>
            <AppText selectable>{m.text}</AppText>
          </Card>
        ))}
        {offers.map(o => <VerifiedOffer key={o.slot_id} offer={o} />)}
        {examples?.map(data => <Option key={data.slot.id} data={data} />)}
        {examples?.length === 0 && <Notice text={t('booking.noSlots')} />}
        {!!error && <Notice tone="error" text={error} />}
        {handoff && <Notice text={t('extra.handoff')} />}
      </ScrollView>
      {!handoff && (
        <View style={[styles.composer, { paddingBottom: Math.max(insets.bottom, spacing.sm) }]}>
          <Field label={t('extra.message')} value={draft} editable={!sending} onChangeText={setDraft}
            onSubmitEditing={() => send(draft.trim())} returnKeyType="send" />
          <View style={styles.actions}>
            <View style={styles.send}>
              <Button icon="send-outline" title={t('extra.send')} disabled={!draft.trim()} loading={sending} onPress={() => send(draft.trim())} />
            </View>
            <View style={styles.admin}>
              <Button variant="secondary" title={t('extra.admin')} disabled={sending} onPress={() => send(t('extra.admin'), true)} />
            </View>
          </View>
        </View>
      )}
    </KeyboardAvoidingView>
  );
}

function VerifiedOffer({ offer }: { offer: Offer }) {
  const { t } = useTranslation();
  const { options } = usePatient();
  const option = options.find(o => o.clinicId === offer.clinic_id && o.branchId === offer.branch_id &&
    o.branch.features.includes('booking'));
  const check = useQuery({
    queryKey: ['patient', 'offer', offer.clinic_id, offer.branch_id, offer.slot_id],
    enabled: !!option && !!offer.slot_id && priced(offer.price),
    queryFn: () => preview(option!, offer.slot_id),
  });
  if (!option || !offer.slot_id || !priced(offer.price)) return <Notice text={t('extra.verify')} />;
  if (check.error instanceof ApiError && check.error.code === 'slot_taken') return <Notice text={t('booking.slotTaken')} />;
  return (
    <QueryState query={check}>
      {data => matchesOffer(offer, data) ? <Option data={data} /> : <Notice text={t('extra.verify')} />}
    </QueryState>
  );
}

function Option({ data }: { data: Preview }) {
  const { t } = useTranslation();
  const { slot } = data;
  return (
    <Card>
      <AppText variant="subtitle">{formatDateTime(slot.start)} · {formatMoney(slot.price) ?? t('booking.priceUnknown')}</AppText>
      <AppText>{data.clinic} · {data.branch}</AppText>
      <AppText muted>{data.doctor} · {data.service}</AppText>
      {priced(slot.price) ? (
        <Button title={t('extra.select')} onPress={() => router.push({
          pathname: '/patient/booking/confirm',
          params: { slotId: slot.id, clinicId: slot.clinic_id, branchId: slot.branch_id, source: 'chat' },
        })} />
      ) : <Notice text={t('extra.verify')} />}
    </Card>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, alignSelf: 'center', width: '100%', maxWidth: 800 },
  body: { padding: spacing.md, gap: 12 },
  mine: {
    alignSelf: 'flex-end', backgroundColor: colors.tint, maxWidth: '86%',
    borderBottomRightRadius: 5, paddingVertical: 12, paddingHorizontal: spacing.md,
  },
  theirs: { alignSelf: 'flex-start', maxWidth: '86%', borderBottomLeftRadius: 5, paddingVertical: 12, paddingHorizontal: spacing.md },
  composer: { padding: spacing.md, gap: 12, borderTopWidth: StyleSheet.hairlineWidth, borderColor: colors.border },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  send: { flexGrow: 1, flexBasis: 158 },
  admin: { flexGrow: 1, flexBasis: 244 },
});
