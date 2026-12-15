## Screen 5: History

**Route:** `/consultations`
**Device Classes:** All
**Purpose:** List saved consultations and reopen or delete one.
**Visual Focus:** The consultation list.
**Design note:** The list owns the screen; the retention notice sits below and the empty state uses the illustration.
**Entry Points:** [Welcome](01-welcome.md), [Consultation Chat](04-consultation-chat.md)
**Exit Points:** [Consultation Chat](04-consultation-chat.md), [Welcome](01-welcome.md)

### Declared Assets

| Asset | Purpose | Block |
|---|---|---|
| Empty history illustration | Show that no consultation has been saved yet and point to Start a consultation. | [Illustration Direction](../branding.md#illustration-direction) |

### Components

| Component | Type | Purpose | Available On | Priority | Data Source |
|---|---|---|---|---|---|
| App header | Library: App header | Shows the product name and links to History and Settings | All | none | Static |
| History list | Display | Shows saved consultations with date, medicines, and follow-up | All | none | READ[Consultation(id, createdAt, followUpDate, status), SummaryItem(text)] |
| Consultation row | Button | Opens the consultation chat | All | Primary | READ[Consultation(id, createdAt, followUpDate)] |
| Start a consultation | Button | Opens Welcome to start a new consultation | All | Secondary | Static |
| Delete consultation | Button | Opens delete confirmation for a consultation | All | Tertiary | Static |
| Delete confirmation | Library: Delete confirmation | Confirms deletion of the selected consultation | All | none | WRITE[Consultation(status)] |
| Retention notice | Display | States that consultations are deleted after 14 days | All | none | Static |
| Back to Welcome | Button | Returns to Welcome | All | Tertiary | Static |

### States

| Scope | State | Condition | What the User Sees |
|---|---|---|---|
| Screen | Loading | The history list is loading | Skeleton rows. |
| Screen | Empty | No saved consultations | The Empty history illustration, a headline, and Start a consultation. |
| Screen | Error | The list cannot load | Inline error with retry. |
| Screen | List | One or more saved consultations | Rows with date, medicines, and follow-up date; the retention notice below. |
| Screen | Offline | No connection | Offline banner; no rows; retry. |
| Screen | Deleted | A consultation was deleted | A deleted notice and the updated list. |
| Delete confirmation | Open | Delete consultation is tapped | The dialog with Cancel and Delete. |
| Delete confirmation | Error | The deletion fails | Inline error with retry; the consultation stays. |
