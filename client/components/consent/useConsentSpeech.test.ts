import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  CONSENT_SPEECH_ERROR_MESSAGE,
  CONSENT_SPEECH_UNAVAILABLE_MESSAGE,
} from './consentCopy';
import { useConsentSpeech } from './useConsentSpeech';

class FakeUtterance {
  text: string;
  lang = '';
  onend: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(text: string) {
    this.text = text;
  }
}

interface FakeSynth {
  speak: ReturnType<typeof vi.fn>;
  cancel: ReturnType<typeof vi.fn>;
  utterances: FakeUtterance[];
}

function installSpeech(): FakeSynth {
  const utterances: FakeUtterance[] = [];
  const synth: FakeSynth = {
    utterances,
    speak: vi.fn((utterance: FakeUtterance) => {
      utterances.push(utterance);
    }),
    cancel: vi.fn(),
  };
  Object.defineProperty(window, 'speechSynthesis', {
    configurable: true,
    value: synth,
  });
  Object.defineProperty(window, 'SpeechSynthesisUtterance', {
    configurable: true,
    value: FakeUtterance,
  });
  return synth;
}

function removeSpeech(): void {
  Object.defineProperty(window, 'speechSynthesis', {
    configurable: true,
    value: undefined,
  });
  Object.defineProperty(window, 'SpeechSynthesisUtterance', {
    configurable: true,
    value: undefined,
  });
}

const originalSpeechDescriptor = Object.getOwnPropertyDescriptor(window, 'speechSynthesis');
const originalUtteranceDescriptor = Object.getOwnPropertyDescriptor(
  window,
  'SpeechSynthesisUtterance',
);

describe('consent summary speech control (FEAT-001, no autoplay)', () => {
  beforeEach(() => {
    removeSpeech();
  });

  afterEach(() => {
    if (originalSpeechDescriptor) {
      Object.defineProperty(window, 'speechSynthesis', originalSpeechDescriptor);
    } else {
      removeSpeech();
    }
    if (originalUtteranceDescriptor) {
      Object.defineProperty(window, 'SpeechSynthesisUtterance', originalUtteranceDescriptor);
    }
  });

  it('does not autoplay and reads the consent summary only after the user toggles play', () => {
    const synth = installSpeech();
    const { result } = renderHook(() => useConsentSpeech());

    expect(synth.speak).not.toHaveBeenCalled();
    expect(result.current.isSpeaking).toBe(false);
    expect(result.current.isSupported).toBe(true);

    act(() => result.current.toggle());

    expect(synth.speak).toHaveBeenCalledTimes(1);
    const spoken = synth.utterances[0];
    expect(spoken.text).toContain('Consent before recording');
    expect(spoken.text).toContain('What is recorded:');
    expect(spoken.text).toContain('Who can see it:');
    expect(spoken.text).toContain('Retention & deletion:');
    expect(spoken.text).toContain('Right to decline:');
    expect(result.current.isSpeaking).toBe(true);

    act(() => result.current.toggle());
    expect(synth.cancel).toHaveBeenCalled();
    expect(result.current.isSpeaking).toBe(false);
  });

  it('resets speaking state when playback ends or fails with a readable notice', () => {
    const synth = installSpeech();
    const { result } = renderHook(() => useConsentSpeech());

    act(() => result.current.toggle());
    act(() => synth.utterances[0].onend?.());
    expect(result.current.isSpeaking).toBe(false);

    act(() => result.current.toggle());
    act(() => synth.utterances[1].onerror?.());
    expect(result.current.isSpeaking).toBe(false);
    expect(result.current.notice).toBe(CONSENT_SPEECH_ERROR_MESSAGE);
  });

  it('shows a graceful unavailable state when speech synthesis is missing', () => {
    const { result } = renderHook(() => useConsentSpeech());
    expect(result.current.isSupported).toBe(false);

    act(() => result.current.toggle());
    expect(result.current.isSpeaking).toBe(false);
    expect(result.current.notice).toBe(CONSENT_SPEECH_UNAVAILABLE_MESSAGE);
  });

  it('cancels playback on unmount', () => {
    const synth = installSpeech();
    const { result, unmount } = renderHook(() => useConsentSpeech());
    act(() => result.current.toggle());
    expect(synth.speak).toHaveBeenCalledTimes(1);
    unmount();
    expect(synth.cancel).toHaveBeenCalled();
  });
});
