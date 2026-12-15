## FEAT-012: Adjust Language, Reading, and Motion Preferences

**Priority:** P1
**Driver:** Folake Adebayo
**Effort:** S
**Depends On:** FEAT-005

**User Story:**
As Folake Adebayo, I want to set the language, text size, and audio, so that the explanation fits how I read and listen.

**Description:**
The patient chooses the explanation language, text size, contrast, whether audio plays automatically, and whether interface motion is reduced. The choices apply to new consultations and can be changed from any explanation.

**Acceptance Criteria:**
- **Given** the settings screen
  **When** the patient chooses a language
  **Then** the preferred-language version is requested for new explanations and opens once ready.
- **Given** the patient increases the text size
  **When** the explanation is shown
  **Then** the text and controls grow without overlapping.
- **Given** the patient turns on high contrast
  **When** the explanation is shown
  **Then** text and controls meet the contrast target.
- **Given** the patient turns on autoplay and the language has audio
  **When** an explanation opens
  **Then** the audio starts after the explanation is visible.
- **Given** the patient turns on reduce motion
  **When** an explanation opens
  **Then** looping motion is replaced by its static frame and transitions are removed.

**Edge Cases & Failure States:**
- Text size at the maximum → the layout reflows and no control is cut off.
- Autoplay is on but the language has no audio → the text opens and the audio control explains why it is disabled.
- The patient changes the language mid-conversation → the current explanation reloads in the new language.
- The device has reduced motion enabled → the app turns reduce motion on, no loop plays, and static content and audio remain.
