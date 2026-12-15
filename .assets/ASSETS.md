# Assets ledger

## brand-mark — Brand Mark

**Source:** branding.md → Brand Identity, Design Character, Design System, Brand Mark & Logo System; screens.md → App header

**Prompt:**
```text
Combination brand mark: an abstract geometric symbol beside a typeset wordmark. One idea: a calm, rounded speech bubble holding a single steady sound-wave line that settles into a flat horizontal stroke, showing a recorded conversation made clear.

Draw the symbol as a single continuous deep-teal #0A4A45 form: a soft, nearly circular speech-bubble outline with a short integrated tail at the lower left, and one horizontal sound-wave line entering from the left edge, rising and falling once gently, then running level to the right edge. Uniform medium-weight stroke, rounded ends and joins, open interior, compact balanced silhouette that stays clearly legible at app-header size and at small icon scale. Flat, single-colour vector linework with clean edges on a transparent background; no gradients, no shadows, no texture, no 3D.

Set the wordmark "MedClarity" deterministically in Noto Sans Display Bold (700), title case with capital M and C, in deep dark teal #062B28, vertically aligned to the symbol cap height and spaced with an even clear gap to its right; the wordmark is typeset, never drawn or generated as lettering.

Compose the lockup on a 1200 × 300 px horizontal canvas (4:1 aspect ratio), symbol on the left at full lockup height, wordmark filling the remaining width, the whole lockup occupying about 90% of the canvas and centered, transparent background.

Output hygiene: vector-ready flat artwork, crisp edges, transparent background, no extra letters, no tagline, no badge, no watermark, no second subject.
```

**Variants:**
- **dark:** recolour the symbol from #0A4A45 to #9FE3D9 and the wordmark from #062B28 to #D9F5F0; keep the form, proportions, layout, and transparent background.

| Slot | File | Status |
|---|---|---|
| master | brand-mark/master.svg | Pending |
| dark | brand-mark/dark.svg | Pending |

## first-visit-illustration — illustration

**Source:** `branding.md` → Illustration Direction; `screens/01-welcome.md` → Declared Assets

**Prompt:**
```text
Flat vector illustration, 960 x 720 px, 4:3 landscape frame, transparent background, centered composition with clear empty margin on all sides. Geometric line art with flat two-tone fills, no gradients, no shadows, no texture. A rounded smartphone stands at a slight tilt on the left with an outlined circular record button and a row of vertical waveform bars on its blank, unlabelled screen; a smooth curved connector arrow sweeps from the phone to the right into a large rounded rectangular explanation card filled #F5FAF9. Inside the card are three stacked icon rows drawn without any text: a capsule, a calendar, and a warning triangle. The phone's outer contour and the card's edge use bold 6 px strokes in deep teal #0A4A45; internal forms use medium 3 px strokes in teal #0F7A72; waveform bars, list rules, and icon details use fine 2 px strokes in near-black green #182220. Flat fills are limited to pale teal #E4F5F2, off-white #F5FAF9, and light cool grey #D5E2DF; no detail thinner than 2 px at 960 x 720 px. From the lower right of the card, a bold #0A4A45 arrow curves downward toward the lower right and points at open space beneath the artwork where the primary action sits. No text, no letters, no numbers, no watermark, no logo, no people, no second scene.
```

| Slot | File | Status |
|---|---|---|
| master | first-visit-illustration/master.svg | Pending |

## processing-motion — motion

**Source:** branding.md → Motion Direction, Design Character, Color Palette; screens/04-consultation-chat.md → Declared Assets, States

**Prompt:**
```text
Flat geometric vector-style motion on a transparent background, square 512×512 frame, 30 fps, 3-second seamless ambient loop, centered with generous transparent margin. One transformation: a staggered five-bar audio waveform in deep teal (#0A4A45) and teal (#0F7A72) with flat pale mint (#E4F5F2) fills streams from left to right as its rounded bars flatten and settle into three stacked horizontal lines inside a softly rounded explanation card filled with near-white (#F5FAF9), outlined in deep teal (#0A4A45), and accented with flat light aqua (#86D4CA) and pale gray-teal (#D5E2DF). Each change settles with a 200 ms ease-out; steady, calm pacing with no bounce or overshoot. The card holds briefly, then the lines gather smoothly back into the waveform so the first and last frames match exactly and the loop repeats with no visible jump. The static reduced-motion frame is the full settled card pose: the rounded card with three complete horizontal lines and a small two-bar waveform accent, complete and balanced on its own. Locked-off flat front-on view; no camera movement, no zoom, no pan. Flat fills only using #0A4A45, #0F7A72, #86D4CA, #E4F5F2, #D5E2DF, and #F5FAF9; no gradients, glow, filters, grain, or texture. Silent, with no audio track. No text, letters, numbers, watermark, logos, or second subject.
```

| Slot | File | Status |
|---|---|---|
| master | processing-motion/master.webm | Pending |

## empty-history-illustration — illustration

**Source:** branding.md → Illustration Direction, Color Palette; screens/05-history.md → Declared Assets; overview.md → Scope

**Prompt:**
```text
Flat vector empty-state illustration in a 4:3 landscape frame, 320 × 240 px. Subject: an open, low, rounded record tray seen from a slight three-quarter angle, holding a single blank rounded consultation card standing upright and half-raised, with a small circular plus badge floating beside its upper-right corner and two short decorative waveform arcs across the card face. One idea: an empty record slot, ready and inviting, with the plus badge as the forward-pointing cue toward starting a new consultation. Calm, centered composition with generous open margin around the subject; the subject sits low and steady, no people, no clutter.

Style: geometric line art with flat two-tone fills. Bold 4 px outline in deep teal-green #0A4A45 for the tray and card; medium 2 px stroke in #0A4A45 for the plus badge, tray rim, and fold edges; fine 2 px lines in muted grey-teal #6C7E7A for the waveform arcs; no detail thinner than 2 px. Rounded caps and joins on every stroke. Flat fills only: pale teal #E4F5F2 and soft teal #86D4CA for the card, pale grey-teal #D5E2DF for the tray body, mist white #F5FAF9 inside the plus circle, with the plus mark in #0A4A45. Crisp clean vector edges, transparent background.

Output hygiene: no text, no letters, no numbers, no labels, no watermark, no gradients, no drop shadows, no photographic texture, no second subject.
```

| Slot | File | Status |
|---|---|---|
| master | empty-history-illustration/master.svg | Pending |
