import { describe, expect, it } from 'vitest';
import type { Preference } from '@/lib/api/types';
import {
  buildSavePreferencesInput,
  canStartConsultation,
  initialWelcomeState,
  showPastConsultations,
  showWelcomeIllustration,
  welcomeReducer,
} from './welcomeState';

/**
 * Welcome state transitions (screen 01-welcome, FEAT-001, FEAT-012, C-002, C-003): the
 * phase follows whether a preference is saved, a failed save keeps the chosen language
 * selected for retry, and a language save always sends the full C-003 field set.
 */

const savedPreference: Preference = {
  id: 'pref-1',
  sessionKey: 'session-key-1',
  language: 'yo',
  textSize: 'large',
  highContrast: true,
  autoplay: true,
  reduceMotion: true,
  updatedAt: '2026-12-15T10:00:00Z',
};

const failure = { message: 'Failed.', code: 'server_error' };

describe('welcome state (screen 01-welcome)', () => {
  it('loads a first visit with the default language and the illustration (Empty)', () => {
    const state = welcomeReducer(initialWelcomeState, {
      type: 'load/succeeded',
      preference: null,
    });

    expect(state.phase).toBe('first-visit');
    expect(state.language).toBe('en-NG');
    expect(showWelcomeIllustration(state)).toBe(true);
    expect(showPastConsultations(state, true)).toBe(false);
  });

  it('loads a returning visit with the saved language and no illustration', () => {
    const state = welcomeReducer(initialWelcomeState, {
      type: 'load/succeeded',
      preference: savedPreference,
    });

    expect(state.phase).toBe('returning');
    expect(state.language).toBe('yo');
    expect(state.savedLanguage).toBe('yo');
    expect(showWelcomeIllustration(state)).toBe(false);
    expect(showPastConsultations(state, true)).toBe(true);
  });

  it('keeps the default language and Start available when loading fails (Error)', () => {
    const state = welcomeReducer(initialWelcomeState, { type: 'load/failed', failure });

    expect(state.phase).toBe('error');
    expect(state.language).toBe('en-NG');
    expect(state.loadFailure).toEqual(failure);
    expect(canStartConsultation(state, true)).toBe(true);
    expect(canStartConsultation(state, false)).toBe(false);
  });

  it('builds a save from the saved preference, preserving the other fields (C-003)', () => {
    expect(buildSavePreferencesInput(savedPreference, 'ha')).toEqual({
      language: 'ha',
      textSize: 'large',
      highContrast: true,
      autoplay: true,
      reduceMotion: true,
    });
  });

  it('builds a first save from the default preference values (C-003)', () => {
    expect(buildSavePreferencesInput(null, 'pcm')).toEqual({
      language: 'pcm',
      textSize: 'default',
      highContrast: false,
      autoplay: false,
      reduceMotion: false,
    });
  });

  it('keeps the chosen language selected on a save failure for retry (Language saved)', () => {
    let state = welcomeReducer(initialWelcomeState, {
      type: 'load/succeeded',
      preference: savedPreference,
    });
    state = welcomeReducer(state, { type: 'language/save-start', language: 'ha' });
    state = welcomeReducer(state, { type: 'language/save-failed', failure });

    expect(state.language).toBe('ha');
    expect(state.savedLanguage).toBe('yo');
    expect(state.saving).toBe(false);
    expect(state.saveFailure).toEqual(failure);
    expect(state.phase).toBe('returning');
  });

  it('moves a first visit to Returning after the first language save', () => {
    let state = welcomeReducer(initialWelcomeState, {
      type: 'load/succeeded',
      preference: null,
    });
    state = welcomeReducer(state, { type: 'language/save-start', language: 'pcm' });
    state = welcomeReducer(state, {
      type: 'language/saved',
      preference: { ...savedPreference, language: 'pcm' },
    });

    expect(state.phase).toBe('returning');
    expect(state.language).toBe('pcm');
    expect(showWelcomeIllustration(state)).toBe(false);
    expect(showPastConsultations(state, true)).toBe(true);
  });

  it('shows Past consultations disabled while offline before any save (Offline)', () => {
    const state = welcomeReducer(initialWelcomeState, {
      type: 'load/succeeded',
      preference: null,
    });

    expect(showPastConsultations(state, false)).toBe(true);
  });
});