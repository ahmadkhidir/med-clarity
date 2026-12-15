## Screen 6: Settings

**Route:** `/settings`
**Device Classes:** All
**Purpose:** Adjust language, text size, contrast, autoplay, and reduce motion, and revoke consent.
**Visual Focus:** The preference controls with the live preview.
**Design note:** Controls form a single column with the preview below on Mobile and Phablet and beside them on Tablet and Desktop; revoke consent sits last as a secondary action.
**Entry Points:** [Welcome](01-welcome.md), [Consultation Chat](04-consultation-chat.md)
**Exit Points:** [Consultation Chat](04-consultation-chat.md), [Welcome](01-welcome.md)

### Components

| Component | Type | Purpose | Available On | Priority | Data Source |
|---|---|---|---|---|---|
| App header | Library: App header | Shows the product name and links to History and Settings | All | none | Static |
| Language select | Input (Select) | Chooses the explanation language | All | none | READ[Preference(language)]; WRITE[Preference(language)] |
| Text size control | Input (Radio) | Chooses default, large, or extra-large text | All | none | READ[Preference(textSize)]; WRITE[Preference(textSize)] |
| High contrast switch | Input (Switch) | Turns high contrast on or off | All | none | READ[Preference(highContrast)]; WRITE[Preference(highContrast)] |
| Autoplay switch | Input (Switch) | Turns audio autoplay on or off | All | none | READ[Preference(autoplay)]; WRITE[Preference(autoplay)] |
| Reduce motion switch | Input (Switch) | Turns reduced motion on or off | All | none | READ[Preference(reduceMotion)]; WRITE[Preference(reduceMotion)] |
| Preview | Display | Shows the current language, text size, contrast, and motion setting | All | none | READ[Preference(language, textSize, highContrast, reduceMotion)] |
| Back to consultation | Button | Returns to Consultation Chat | All | Primary | Static |
| Revoke consent | Button | Opens the delete confirmation to revoke consent and delete the consultation | All | Secondary | Static |
| Delete confirmation | Library: Delete confirmation | Confirms consent revocation and deletion | All | none | WRITE[ConsentRecord(revokedAt)] |

### States

| Scope | State | Condition | What the User Sees |
|---|---|---|---|
| Screen | Loading | Preferences are loading | Skeleton controls. |
| Screen | Empty | No preferences are saved yet | Default values in every control and the preview. |
| Screen | Error | Preferences fail to load or save | Inline error with retry; the previous values stay. |
| Screen | Default | Default preferences are active | Controls at default values and the preview. |
| Screen | Language selected | A language is chosen | The preview updates; an audio note appears when the language has no audio. |
| Screen | Text size preview | Text size changes | The preview reflows without clipping controls. |
| Screen | Contrast preview | High contrast toggles | The preview contrast changes. |
| Screen | Reduce motion | Reduce motion toggles | Looping motion stops in the preview and transitions are removed. |
| Screen | Save error | A preference cannot be saved | Inline save error; the previous preference stays. |
| Screen | Offline | No connection | Offline banner; changes cannot be saved. |
| Preview | Audio unavailable | The selected language has no audio | The preview states that audio is disabled and offers English audio. |
| Preview | Autoplay on | Autoplay is on and the language has audio | The preview states that audio starts after the explanation is visible. |
| Delete confirmation | Open | Revoke consent is tapped | The dialog with Cancel and Delete. |
| Delete confirmation | Error | The revocation fails | Inline error with retry; the consultation stays. |
