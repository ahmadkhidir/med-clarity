## FEAT-007: Translate the Explanation

**Priority:** P0
**Driver:** Hauwa Sani
**Effort:** S
**Depends On:** FEAT-005

**User Story:**
As Hauwa Sani, I want the explanation in Hausa, so that I can reinforce it in the patient's language.

**Description:**
The patient or caregiver chooses one of the five supported languages and the explanation is rewritten in that language. Section headings, instructions, and warnings are translated, while the clinician's quotes stay in the original language with a translation beside them.

**Model Behavior:**
- **Input:** the explanation text, its citation identifiers, and the target language.
- **Output:** the explanation in the target language with the same sections and citation identifiers; each quote keeps the original text and gains a translation.
- **Output contract:** structured sections with citation identifiers preserved; the client links each translated statement to the same source as the original.
- **Fallback:** if translation fails, the source-language explanation stays and a notice says the translation is unavailable; citations are never dropped.

**Acceptance Criteria:**
- **Given** an English explanation
  **When** the patient chooses Yoruba
  **Then** the headings and plain-language statements are in Yoruba and every citation still opens the same source.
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
