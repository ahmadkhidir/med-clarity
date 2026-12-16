# Screens

## Screens Overview

> This document specifies the product's screens as requirements, not as a build. A screen is a navigation destination with one route: it states the components that must be present and the states those components must handle. The implementer owns composition, hierarchy, spacing, type, and colour, derived from `branding.md`'s Design Character and the screen's `Visual Focus`.

## Screen Inventory

| # | Screen Name | File | Route | Interfaces | Related Features |
|---|---|---|---|---|---|
| 1 | Welcome | [01-welcome](screens/01-welcome.md) | `/` | Web | FEAT-001, FEAT-007, FEAT-011, FEAT-012 |
| 2 | Consent | [02-consent](screens/02-consent.md) | `/consultations/new/consent` | Web | FEAT-001 |
| 3 | Record | [03-record](screens/03-record.md) | `/consultations/new/record` | Web | FEAT-002, FEAT-003 |
| 4 | Consultation Chat | [04-consultation-chat](screens/04-consultation-chat.md) | `/consultations/:consultationId` | Web | FEAT-003, FEAT-004, FEAT-005, FEAT-006, FEAT-007, FEAT-008, FEAT-009, FEAT-010, FEAT-011, FEAT-012 |
| 5 | History | [05-history](screens/05-history.md) | `/consultations` | Web | FEAT-003, FEAT-005, FEAT-008, FEAT-011 |
| 6 | Settings | [06-settings](screens/06-settings.md) | `/settings` | Web | FEAT-001, FEAT-007, FEAT-008, FEAT-012 |

## Navigation Map

```mermaid
flowchart TD
    Welcome[Welcome] -->|Start a consultation| Consent[Consent]
    Welcome -->|Past consultations| History[History]
    Welcome -->|Settings| Settings[Settings]
    Consent -->|Approved| Record[Record]
    Consent -->|Back| Welcome
    Record -->|Recording accepted| Chat[Consultation Chat]
    Record -->|Back| Consent
    Chat -->|Retake after no usable speech| Record
    Chat -->|Open history| History
    Chat -->|Expired or deleted| Welcome
    Chat -->|Open settings| Settings
    History -->|Open consultation| Chat
    History -->|Back| Welcome
    Settings -->|Back to consultation| Chat
    Settings -->|Back to Welcome| Welcome
```

## Component Library

### App header

| Component | Type | Purpose | Available On | Priority | Data Source |
|---|---|---|---|---|---|
| Product name | Display | Shows the product name on every screen | All | none | Static |
| History link | Button | Opens History | All | none | Static |
| Settings link | Button | Opens Settings | All | none | Static |

### Audio player

| Component | Type | Purpose | Available On | Priority | Data Source |
|---|---|---|---|---|---|
| Play or pause | Button | Plays or pauses the explanation audio | All | Secondary | READ[Component state] |
| Playback progress | Display | Shows how much of the explanation has played | All | none | READ[Component state] |
| Language label | Display | Shows the language being read | All | none | Slot.label |

### Evidence sheet (Bottom sheet)

| Component | Type | Purpose | Available On | Priority | Data Source |
|---|---|---|---|---|---|
| Sheet title | Display | Names the evidence sheet | All | none | Static |
| Quote | Display | Shows the transcript quote or reference field | All | none | Slot.quote |
| Timestamp | Display | Shows when the quote was spoken | All | none | Slot.quote-start |
| Play segment | Button | Plays the quoted segment | All | Secondary | READ[Component state] |
| Close sheet | Button | Closes the evidence sheet | All | Tertiary | READ[Component state] |

### Language picker (Bottom sheet)

| Component | Type | Purpose | Available On | Priority | Data Source |
|---|---|---|---|---|---|
| Picker title | Display | Names the language choice | All | none | Static |
| Language options (Radio) | Input | Lists the five supported languages | All | none | READ[Component state] |
| Audio note | Display | Says when the chosen language has no audio | All | none | READ[Component state] |
| Apply language | Button | Applies the chosen language to the explanation | All | Primary | READ[Component state] |
| Close picker | Button | Closes the picker without applying | All | Tertiary | READ[Component state] |

### Prescription photo (Bottom sheet)

| Component | Type | Purpose | Available On | Priority | Data Source |
|---|---|---|---|---|---|
| Sheet title | Display | Names the prescription photo check | All | none | Static |
| Photo upload (File upload) | Input | Takes or chooses a prescription or pack photo | All | none | READ[Component state] |
| Medicine name | Display | Shows each medicine name read from the photo | All | none | Slot.medicine-name |
| Strength | Display | Shows each strength read from the photo | All | none | Slot.strength |
| Printed dose | Display | Shows each printed dose read from the photo | All | none | Slot.printed-dose |
| Check status | Display | Shows confirmed, mismatch, or unverified for each medicine | All | none | Slot.status |
| Confirm medicine | Button | Confirms the medicine fields for this consultation | All | Primary | READ[Component state] |
| Retake photo | Button | Asks for a clearer photo | All | Secondary | READ[Component state] |
| Manual entry | Button | Lets the patient type the medicine details when the photo is unreadable | All | Secondary | READ[Component state] |
| Choose visit medicine | Button | Uses the medicine named in the visit after a mismatch | All | Secondary | READ[Component state] |
| Choose photo medicine | Button | Uses the medicine read from the photo after a mismatch | All | Secondary | READ[Component state] |
| Consultation match (Checkbox) | Input | Confirms the medicine belongs to this consultation | All | none | READ[Component state] |

### Delete confirmation (Dialog)

| Component | Type | Purpose | Available On | Priority | Data Source |
|---|---|---|---|---|---|
| Dialog title | Display | Names the consultation or consent being deleted | All | none | Static |
| Dialog message | Display | States that audio and transcript are deleted within 24 hours | All | none | Static |
| Cancel | Button | Keeps the consultation | All | Secondary | READ[Component state] |
| Delete | Button | Confirms deletion | All | Primary | READ[Component state] |
