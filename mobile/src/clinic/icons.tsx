import Feather from '@expo/vector-icons/Feather';
import { useContext, type ComponentProps } from 'react';
import { Ink } from './hosts';

function icon(name: ComponentProps<typeof Feather>['name']) {
  function SymbolIcon({ size = 18 }: { size?: number }) {
    return <Feather name={name} size={size} color={useContext(Ink)} />;
  }
  // Hosts lay out text with icons on one line, like the browser does.
  return Object.assign(SymbolIcon, { inline: true });
}
export const Bot = icon('message-circle'),
  Check = icon('check'),
  MessageSquare = icon('message-square'),
  Send = icon('send'),
  ShieldCheck = icon('shield'),
  UserRound = icon('user'),
  ArrowRight = icon('arrow-right'),
  BellRing = icon('bell'),
  CalendarDays = icon('calendar'),
  Clock3 = icon('clock'),
  FlaskConical = icon('droplet'),
  MapPin = icon('map-pin'),
  RefreshCw = icon('refresh-cw'),
  ClipboardCheck = icon('clipboard'),
  FileText = icon('file-text'),
  Mic = icon('mic'),
  Plus = icon('plus'),
  ChartNoAxesCombined = icon('bar-chart'),
  Clock = Clock3,
  BusFront = icon('truck'),
  CalendarCheck2 = CalendarDays,
  ChevronRight = icon('chevron-right'),
  Copy = icon('copy'),
  HandHeart = icon('heart'),
  Route = icon('map'),
  Wallet = icon('credit-card');
