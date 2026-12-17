## FEAT-007: Translate the Explanation

**Priority:** P0
**Driver:** Hauwa Sani
**Effort:** S
**Depends On:** FEAT-005

**User Story:**
As Hauwa Sani, I want the explanation in Hausa, so that I can reinforce it in the patient's language.

**Description:**
The initial explanation is stored in en-NG. The patient or caregiver chooses one of the other four supported languages and a translated explanation version is created on request in that language, preserving citation identifiers and doses. Section headings, instructions, and warnings are translated, while the clinician's quotes stay in the original language with a translation beside them.

**Model Behavior:**
- **Input:** the en-NG explanation text, its citation identifiers, and the target language.
- **Output:** a translated explanation version in the target language with the same sections, citation identifiers, and doses; each quote keeps the original text and gains a translation.
- **Output contract:** structured sections with citation identifiers and doses preserved; the translated version is pending, ready, or failed, and the client links each translated statement to the same source as the original.
- **Provider output:** structured JSON from Muse Ember 1.1 through the OpenAI-compatible Responses API (pinned in [architecture](../architecture.md)), preserving citation identifiers and doses; malformed output follows the fallback rule below.
- **Fallback:** if translation fails, the translated version is failed, the en-NG explanation stays, and a notice says the translation is unavailable; citations are never dropped.

**Acceptance Criteria:**
- **Given** an English explanation
  **When** the patient chooses Yoruba
  **Then** the headings and plain-language statements are in Yoruba, every citation still opens the same source, and every dose is preserved.
- **Given** a translated explanation
  **When** a quote is shown
  **Then** the original quote and its translation appear together.
- **Given** a language with no audio voice
  **When** the patient chooses it
  **Then** the text is translated and the audio control is disabled with the reason.
- **Given** translation fails
  **When** the patient waits for the result
  **Then** the English explanation remains and a notice offers a retry.

**Edge Cases & Failure States:**
- Medicine names have no standard translation → the name stays in its original form and the explanation adds a short description.
- Numbers, doses, and units are preserved exactly → the translated text shows the same figures.
- The target language is the same as the source → the control is disabled and no request is made.
- The explanation contains a mix of English and Pidgin quotes → each quote keeps its original wording.
