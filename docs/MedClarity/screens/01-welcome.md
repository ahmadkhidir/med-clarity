## Screen 1: Welcome

**Route:** `/`
**Device Classes:** All
**Purpose:** Introduce MedClarity, state its boundary, choose a language, and start a consultation or open History.
**Visual Focus:** The Start a consultation action.
**Design note:** The promise and the boundary own the top of the screen; language selection and secondary links sit below. The first-visit illustration appears only before the first consultation and yields to the actions on returning visits.
**Entry Points:** Direct visit; expired link redirect from [Consultation Chat](04-consultation-chat.md)
**Exit Points:** [Consent](02-consent.md), [History](05-history.md), [Settings](06-settings.md)

### Declared Assets

| Asset | Purpose | Block |
|---|---|---|
| First-visit illustration | Show that the first visit turns a recorded consultation into a plain explanation and point to Start a consultation. | [Illustration Direction](../branding.md#illustration-direction) |

### Components

| Component | Type | Purpose | Available On | Priority | Data Source |
|---|---|---|---|---|---|
| App header | Library: App header | Shows the product name and links to History and Settings | All | none | Static |
| Welcome title | Display | Names the product and the one-line promise | All | none | Static |
| Boundary notice | Display | States that MedClarity explains a consultation and does not diagnose or change treatment | All | none | Static |
| Language select | Input (Select) | Chooses the explanation language | All | none | READ[Preference(language)]; WRITE[Preference(language)] |
| Start a consultation | Button | Opens Consent for a new consultation | All | Primary | Static |
| Past consultations | Button | Opens History | All | Secondary | Static |
| Settings link | Button | Opens Settings | All | Tertiary | Static |

### States

| Scope | State | Condition | What the User Sees |
|---|---|---|---|
| Screen | Loading | The page is loading | App header and a skeleton for the title and actions. |
| Screen | Empty | First visit with no saved preferences | The First-visit illustration, the promise, the boundary notice, language select, and Start a consultation. |
| Screen | Error | Preferences cannot be loaded | Inline error with retry, default language, and Start a consultation still available. |
| Screen | Returning visit | A saved preference exists | The promise, boundary notice, language select, Start a consultation, and Past consultations without the illustration. |
| Screen | Offline | No connection | Offline banner; Start a consultation and Past consultations disabled with a retry message. |
| Language select | Language saved | The language is saved | The chosen language stays selected; a save error shows inline with retry. |
