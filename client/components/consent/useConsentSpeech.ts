'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import {
  CONSENT_SPEECH_ERROR_MESSAGE,
  CONSENT_SPEECH_UNAVAILABLE_MESSAGE,
  buildConsentSpeechText,
} from './consentCopy';

/**
 * Browser speech playback for the consent summary (FEAT-001, screen 02-consent).
 *
 * Speech starts only from an explicit user action, cleans up on unmount, and reports a
 * readable fallback when a browser has no speech synthesis or playback errors out.
 */

interface SpeechSupport {
  synth: SpeechSynthesis;
  Utterance: typeof SpeechSynthesisUtterance;
}

function getSpeechSupport(): SpeechSupport | null {
  if (typeof window === 'undefined') return null;
  const synth = window.speechSynthesis;
  const Utterance = window.SpeechSynthesisUtterance;
  if (!synth || typeof Utterance !== 'function') return null;
  return { synth, Utterance };
}

function cancelSpeechHandlers(utterance: SpeechSynthesisUtterance | null): void {
  if (!utterance) return;
  utterance.onend = null;
  utterance.onerror = null;
}

export interface ConsentSpeechController {
  isSpeaking: boolean;
  isSupported: boolean | null;
  notice: string | null;
  toggle: () => void;
  stop: () => void;
}

export function useConsentSpeech(): ConsentSpeechController {
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [isSupported, setIsSupported] = useState<boolean | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const utteranceRef = useRef<SpeechSynthesisUtterance | null>(null);
  const speakingRef = useRef(false);

  useEffect(() => {
    setIsSupported(getSpeechSupport() !== null);
  }, []);

  const stop = useCallback(() => {
    const support = getSpeechSupport();
    if (support) {
      try {
        support.synth.cancel();
      } catch {
        // Speech synthesis can be unavailable despite the global; nothing else to stop.
      }
    }
    cancelSpeechHandlers(utteranceRef.current);
    utteranceRef.current = null;
    speakingRef.current = false;
    setIsSpeaking(false);
  }, []);

  useEffect(() => {
    return () => {
      const support = getSpeechSupport();
      if (support) {
        try {
          support.synth.cancel();
        } catch {
          // Ignore teardown failures.
        }
      }
      cancelSpeechHandlers(utteranceRef.current);
      utteranceRef.current = null;
      speakingRef.current = false;
    };
  }, []);

  const toggle = useCallback(() => {
    const support = getSpeechSupport();
    if (!support) {
      setIsSpeaking(false);
      setNotice(CONSENT_SPEECH_UNAVAILABLE_MESSAGE);
      return;
    }
    if (speakingRef.current) {
      stop();
      setNotice(null);
      return;
    }
    try {
      support.synth.cancel();
      const utterance = new support.Utterance(buildConsentSpeechText());
      utterance.lang = document.documentElement.lang || 'en-NG';
      utterance.onend = () => {
        if (utteranceRef.current !== utterance) return;
        utteranceRef.current = null;
        speakingRef.current = false;
        setIsSpeaking(false);
      };
      utterance.onerror = () => {
        if (utteranceRef.current !== utterance) return;
        utteranceRef.current = null;
        speakingRef.current = false;
        setIsSpeaking(false);
        setNotice(CONSENT_SPEECH_ERROR_MESSAGE);
      };
      utteranceRef.current = utterance;
      speakingRef.current = true;
      setIsSpeaking(true);
      setNotice(null);
      support.synth.speak(utterance);
    } catch {
      utteranceRef.current = null;
      speakingRef.current = false;
      setIsSpeaking(false);
      setNotice(CONSENT_SPEECH_UNAVAILABLE_MESSAGE);
    }
  }, [stop]);

  return { isSpeaking, isSupported, notice, toggle, stop };
}
