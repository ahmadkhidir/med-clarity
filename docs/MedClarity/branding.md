# Brand & Design System

## Brand Identity

| Field | Value |
|---|---|
| Product Name | MedClarity (working name) |
| Tagline | Know what your doctor said. |
| Brand Personality | Modern, warm, clear, intelligent, steady |
| Tone of Voice | Plain words and short sentences. No jargon, no false certainty, no baby talk. State what the visit says, show the source, and say so when the record is unclear. |

## Design Character

*The feel the UI carries: audience, character, motion, and the inspirations to adapt during implementation. Direction for composition and tone, not a layout.*

**Audience:** Patients and caregivers in Nigeria with limited English or health literacy, often on a low-end Android phone and a weak connection; see [overview](overview.md) Target Audience and [user-personas](user-personas.md).

**Feels like:** A calm, sharp assistant with good taste: modern, warm, legible, quietly intelligent.

**Must not feel like:** A hospital form, a toy chatbot, a startup landing page, or an alarm panel.

**Motion character:** Quietly alive. Streaming text settles in place without bounce, listening states breathe gently, sheets rise with a short ease-out, and nothing celebrates or flashes.

**Inspirations to pick from:**
- WhatsApp, reliable audio on older devices and weak networks (https://www.whatsapp.com/features) - borrow: the single play control, steady progress, and message rhythm; leave: notification clutter and group-chat density.
- PiggyVest, plain-language confidence for a mass Nigerian audience (https://www.piggyvest.com/) - borrow: one clear primary action on a rounded, softly shadowed card; leave: playful savings metaphors and promotional density.
- Headspace, calm wellness surfaces (https://www.headspace.com/) - borrow: generous whitespace, soft geometry, and gentle motion; leave: the illustrated character world and subscription upsell banners.

## Design System

### Responsive & Device Targets

| Device class | Breakpoint | Input | Layout posture |
|---|---|---|---|
| Mobile | 0-439 px (base) | Touch | Single column, full width, composer pinned to the bottom |
| Phablet | 440-767 px | Touch | Single column, full width, 16 px side margins, composer pinned to the bottom |
| Tablet | 768-1023 px | Touch and pointer | Single centered column, max 720 px, evidence in a slide-over sheet |
| Desktop | 1024 px+ | Pointer and keyboard | Two panes: conversation on the left, evidence on the right |

These are design targets, not device filters; a device in a range uses that class.

### Color Palette

| Token | Light | Dark | Role |
|---|---|---|---|
| primary-900 | #062B28 | #D9F5F0 | Primary text on light surfaces, wordmark on light |
| primary-700 | #0A4A45 | #9FE3D9 | Filled primary buttons, links, brand fills |
| primary-500 | #0F7A72 | #3CC7B8 | Active states, focus ring, outlines |
| primary-300 | #86D4CA | #1E615A | Selected backgrounds, decorative rules |
| primary-100 | #E4F5F2 | #0B3834 | Tints, secondary button fill, brand text on dark |
| neutral-900 | #182220 | #F3F8F7 | Primary text on light surfaces |
| neutral-700 | #384744 | #CBD8D5 | Secondary text |
| neutral-500 | #6C7E7A | #92A5A1 | Borders, disabled text |
| neutral-300 | #D5E2DF | #354744 | Dividers, secondary surfaces |
| neutral-100 | #F5FAF9 | #172523 | Page and card surfaces |
| error-900 | #5C1610 | #FFDAD6 | Text on error tints |
| error-700 | #A1261B | #FFB4AB | Destructive buttons |
| error-500 | #D53F32 | #FF8A7E | Error borders and icons |
| error-300 | #FFB8B0 | #8E2F27 | Selected error backgrounds |
| error-100 | #FFE6E2 | #40100C | Error tints |
| warning-900 | #4A2A00 | #FFE2B8 | Text on warning tints |
| warning-700 | #8A5200 | #FFC46B | Warning actions |
| warning-500 | #C77C00 | #F0A020 | Warning borders and icons |
| warning-300 | #FFD79A | #7A4A00 | Selected warning backgrounds |
| warning-100 | #FFF3DC | #3A2400 | Warning tints |

| Role | Token |
|---|---|
| surface | neutral-100 |
| surface-secondary | neutral-300 |
| text-primary | neutral-900 |
| text-secondary | neutral-700 |
| border | neutral-500 |
| theme-color | primary-700 |

### Typography

| Role | Font | Fallback |
|---|---|---|
| Display and headings | Noto Sans Display | system-ui, sans-serif |
| Body | Noto Sans | system-ui, sans-serif |

| Token | Mobile | Phablet | Tablet | Desktop | Weight | Line height | Usage |
|---|---|---|---|---|---|---|---|
| display | 28px | 30px | 34px | 40px | 700 | 1.1 | Welcome and empty states |
| heading-lg | 22px | 24px | 26px | 30px | 700 | 1.15 | Screen titles |
| heading-md | 18px | 19px | 20px | 22px | 600 | 1.25 | Section headings |

| Token | Value | Weight | Line height | Usage |
|---|---|---|---|---|
| body-lg | 18px | 400 | 1.5 | Explanation text |
| body-md | 16px | 400 | 1.5 | Chat messages and transcript |
| label | 14px | 500 | 1.3 | Buttons, tabs, field labels |
| caption | 12px | 400 | 1.4 | Timestamps, citations, helper text |

### Spacing & Sizing

| Token | Value | Usage |
|---|---|---|
| space-1 | 4px | Icon padding, tight gaps |
| space-2 | 8px | Inline gaps, chip padding |
| space-3 | 12px | Control inner spacing |
| space-4 | 16px | Default gap, card padding |
| space-5 | 24px | Section gap, screen margin on mobile |
| space-6 | 32px | Gaps between blocks |
| space-7 | 48px | Welcome and empty-state spacing |
| space-8 | 64px | Desktop section spacing |

| Token | Mobile | Phablet | Tablet | Desktop | Usage |
|---|---|---|---|---|---|
| control-height | 52px | 52px | 48px | 44px | Primary and secondary buttons |
| control-sm | 44px | 44px | 44px | 36px | Icon buttons and compact controls |
| touch-target | 44px | 44px | 44px | 36px | Minimum hit area |

| Token | Value | Usage |
|---|---|---|
| icon-size | 24px | Icons inside controls |

| Token | Value | Usage |
|---|---|---|
| radius-sm | 8px | Inputs, tags |
| radius-md | 12px | Buttons, compact cards |
| radius-lg | 20px | Message bubbles, cards, bottom sheets |
| radius-xl | 28px | Full-screen panels, welcome cards |
| radius-full | 999px | Chips, avatars, play button |
| border-1 | 1px | Default border |
| border-2 | 2px | Focus ring and error border |

### Shadows & Elevation

| Token | Light | Dark | Usage |
|---|---|---|---|
| shadow-1 | 0 1px 2px rgba(6, 43, 40, 0.06), 0 1px 3px rgba(6, 43, 40, 0.08) | 0 1px 2px rgba(0, 0, 0, 0.5) | Message bubbles and cards |
| shadow-2 | 0 6px 16px rgba(6, 43, 40, 0.10) | 0 6px 16px rgba(0, 0, 0, 0.55) | Popovers and bottom sheets |
| shadow-3 | 0 16px 40px rgba(6, 43, 40, 0.14) | 0 16px 40px rgba(0, 0, 0, 0.65) | Evidence sheets and dialogs |
| shadow-4 | 0 28px 72px rgba(6, 43, 40, 0.20) | 0 28px 72px rgba(0, 0, 0, 0.75) | Full-screen takeovers |

### Internationalization & Localization

| Aspect | Decision |
|---|---|
| Launch locales | English (en-NG), Nigerian Pidgin (pcm), Hausa (ha), Yoruba (yo), Igbo (ig) |
| Direction | Left to right |
| Text expansion | Allow 40% growth over English |
| Formats | Dates, numbers, and currency through locale APIs; medicine names, doses, and units keep their source form |
| Content | Strings externalized; no concatenated sentences; source quotes stay in the original language |
| Fallback | English with a visible notice when a translation is missing |

Noto Sans Display and Noto Sans cover the Latin script and the extended characters used by the five locales; the fallback is system-ui, sans-serif.

## Brand Mark & Logo System

The mark is informed by [overview](overview.md), the Brand Identity, the Design Character, and the Design System above, and has no separate brief. The build layer derives the mark and wordmark from these decisions.

## Accessibility

**Target:** NFR-034, WCAG 2.2 Level AA. This section implements that level and never sets it.

- **Contrast:** 4.5:1 for normal text, 3:1 for large text and UI components.
- **Accessible color:** dark text on a light tint, never white on primary-500; filled primary uses primary-700 with primary-100.
- **Touch targets:** 44x44px on touch and coarse-pointer devices; 36-40px with spacing on pointer-only devices.
- **Focus:** a visible 2px primary-500 ring at 2px offset on every interactive element.
- **Color independence:** color is never the only carrier; pair it with an icon, label, or pattern.
- **Screen reader:** alt text on images, labels on inputs, aria-live for streaming and new messages, and named audio controls.
- **Motion:** respect reduced-motion settings, provide an in-app reduce-motion toggle, pause loops off-screen, never flash, and never autoplay audio before a tap.
- **Text:** the app text-size control changes body text without clipping controls.

## Asset Style Guide

### Iconography Direction

| Aspect | Direction |
|---|---|
| Grid and stroke | 24 px grid, 2 px stroke |
| Style | Outlined |
| Corner radius | Rounded caps and joins |
| Set | Lucide (ISC licence), used as-is; if a declared icon is missing, choose another single set, never redraw or mix |
| States | Default neutral-700; active primary-700; disabled neutral-500 |
| Render target | SVG-ready vector, single colour, transparent background, no text, no gradients |

### Illustration Direction

| Aspect | Direction |
|---|---|
| Style | Geometric line art with flat two-tone fills |
| Line weight | Bold outline for primary shapes, medium for forms, fine for detail |
| Palette | Duotone with primary and neutral tokens; warning tokens for caution states |
| Usage | Empty states, onboarding, and dividers |
| Render target | Flat vector, transparent background, no text, no gradients unless stated |

### Motion Direction

| Aspect | Direction |
|---|---|
| Shot grammar | UI state transitions and short ambient loops; one transformation per loop; no camera movement |
| Camera feel | None; flat interface |
| Pacing | 180-240 ms for transitions, 2-4 s for ambient loops, ease-out |
| Loop character | Continuous with no visible jump; pauses off-screen; static frame under reduced motion |
| Grade | Token colors only; no filters |
| Audio | None |
| Render target | Rendered video or animation, no text burn-in, loop per instance, audio only when stated |
