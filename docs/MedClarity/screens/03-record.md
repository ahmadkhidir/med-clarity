## Screen 3: Record

**Route:** `/consultations/new/record`
**Device Classes:** All
**Purpose:** Record the consultation live or upload an audio file after consent is complete, including a replacement after a rejected or unusable recording.
**Visual Focus:** The record control and the recording indicator.
**Design note:** The record control owns the center; the timer and indicator sit beside it; upload and the ten-minute rule sit below.
**Entry Points:** [Consent](02-consent.md), [Consultation Chat](04-consultation-chat.md)
**Exit Points:** [Consultation Chat](04-consultation-chat.md), [Consent](02-consent.md)

### Components

| Component | Type | Purpose | Available On | Priority | Data Source |
|---|---|---|---|---|---|
| App header | Library: App header | Shows the product name and links to History and Settings | All | none | Static |
| Recording indicator | Feedback | Shows the active recording state and timer | All | none | READ[Screen state]; READ[Recording(durationSeconds, status)] |
| Record button | Button | Starts recording the consultation | All | Primary | WRITE[Recording(status, uploadedAt)] |
| Pause button | Button | Pauses and resumes the recording | All | Secondary | READ[Screen state] |
| Stop button | Button | Stops the recording and starts the upload | All | Secondary | WRITE[Recording(status)] |
| Upload recording | Input (File upload) | Accepts an audio file up to ten minutes | All | Tertiary | WRITE[Recording(objectKey, durationSeconds, mimeType, sizeBytes, uploadedAt)] |
| Recording help | Display | Explains microphone permission, accepted formats, and the ten-minute cap | All | none | Static |
| Back to Consent | Button | Returns to Consent | All | Tertiary | Static |

### States

| Scope | State | Condition | What the User Sees |
|---|---|---|---|
| Screen | Loading | The recorder is starting | Spinner and disabled record button. |
| Screen | Empty | No recording has started | Record button, upload control, and recording help. |
| Screen | Error | Microphone denied or upload failed | Inline reason with retry and the upload option. |
| Screen | Recording | Recording is active | Recording indicator, timer, Pause button, and Stop button. |
| Screen | Paused | Recording is paused | Paused indicator with Resume and Stop. |
| Screen | Over ten minutes | The ten-minute cap is reached | Recording stops and a limit notice appears. |
| Screen | No audible speech | The upload speech check fails | "No audible speech" with retake and upload actions; an accepted replacement replaces the rejected recording on the same consultation. |
| Screen | Too short | The recording is shorter than three seconds | The screen asks for a longer recording and offers a retake. |
| Screen | Offline | The connection is lost | Offline banner; recording pauses; retry upload when the connection returns. |
