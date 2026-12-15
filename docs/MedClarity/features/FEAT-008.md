## FEAT-008: Read the Explanation Aloud

**Priority:** P0
**Driver:** Folake Adebayo
**Effort:** S
**Depends On:** FEAT-005

**User Story:**
As Folake Adebayo, I want to hear the explanation, so that I do not have to read English.

**Description:**
The patient can play the explanation as audio in English or Hausa, with play, pause, and replay. The text stays on screen and highlights the part being read. When the current language has no audio voice, the app says so and offers the English audio.

**Model Behavior:**
- **Input:** the explanation text and a supported audio language.
- **Output:** audio for the explanation.
- **Output contract:** an audio stream with a duration; the client offers play, pause, and replay and keeps the text visible.
- **Fallback:** if audio fails or the language has no voice, the text remains and a notice says audio is unavailable; English audio is offered when possible.

**Acceptance Criteria:**
- **Given** an English explanation
  **When** the patient taps play
  **Then** the audio reads the explanation and the current sentence is highlighted.
- **Given** audio is playing
  **When** the patient taps pause and then play
  **Then** the audio resumes from the paused point.
- **Given** a Yoruba explanation
  **When** the patient taps play
  **Then** the app says Yoruba audio is unavailable and offers the English audio.
- **Given** the device blocks autoplay
  **When** the explanation opens
  **Then** the play control is visible and no audio starts without a tap.

**Edge Cases & Failure States:**
- Audio generation fails → the text remains and a retry control appears.
- The explanation is longer than the audio limit → it is read in parts, with the next part queued.
- The patient changes the language during playback → playback stops and the new language is offered.
- The device volume is muted → the app does not claim the audio played; the play state remains visible.
