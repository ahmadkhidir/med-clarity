import type { Metadata } from 'next';
import { WelcomeScreen } from '@/components/welcome/WelcomeScreen';

export const metadata: Metadata = {
  title: 'Welcome',
};

/** Welcome route `/` (screen 01-welcome, FEAT-001, FEAT-012, C-002, C-003). */
export default function WelcomePage() {
  return <WelcomeScreen />;
}
