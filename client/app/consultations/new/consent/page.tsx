import type { Metadata } from 'next';
import { ConsentScreen } from '@/components/consent/ConsentScreen';

export const metadata: Metadata = {
  title: 'Consent',
};

/** Consent route `/consultations/new/consent` (screen 02-consent, FEAT-001). */
export default function ConsentPage() {
  return <ConsentScreen />;
}
