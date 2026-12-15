# Assets ledger

## brand-mark — Brand Mark

**Source:** branding.md → Brand Identity, Design Character, Design System, Brand Mark & Logo System; screens.md → App header; Stitch project MedClarity (`projects/17458754848807280155`) Design System App Header

**Prompt:**
```text
Symbol for a brand mark: a rounded speech bubble containing a medical plus sign and a steady sound waveform. One idea: a clinician's spoken guidance carried clearly inside one calm speech bubble.

Draw the bubble as a soft, horizontally rounded speech-bubble silhouette centered on a square 128 × 128 px canvas, occupying roughly four-fifths of the frame with even transparent margins, with a short rounded tail at the lower left angled down and left. Fill the bubble with pale mint #E4F5F2 and outline it with a bold, uniform deep-teal #0A4A45 stroke with rounded joins and a rounded tail tip. Fill the right half of the bubble interior with a soft aqua #86D4CA shape following the inner curve at 45% opacity, leaving the left half pale mint.

Inside the bubble on the left, draw a bold rounded plus sign in deep teal #0A4A45. Inside on the right, draw three evenly spaced vertical rounded waveform bars vertically centered: a short aqua #0F7A72 bar, a taller deep-teal #0A4A45 bar, and a short aqua #0F7A72 bar, all clear of the bubble outline.

Flat, clean vector linework on a transparent background; no gradients, no shadows, no texture, no 3D. Output hygiene: symbol only, no lettering, no wordmark, no tagline, no badge, no watermark, no second subject; the wordmark is typeset separately and is never part of this artwork.
```

**Variants:**
- **dark:** recolour #E4F5F2 to #0B3834, #86D4CA to #1E615A at 45% opacity, #0A4A45 to #9FE3D9, and #0F7A72 to #3CC7B8; keep the form, proportions, and transparent background.
- **favicon:** render the master symbol as the multi-size favicon at 16×16 and 32×32 px; keep the form, colours, and proportions.
- **icon-180:** render the master symbol at 180×180 px; keep the form, colours, and proportions.
- **icon-192:** render the master symbol at 192×192 px; keep the form, colours, and proportions.
- **icon-512:** render the master symbol at 512×512 px; keep the form, colours, and proportions.

| Slot | File | Status |
|---|---|---|
| master | brand-mark/master.svg | Done |
| dark | brand-mark/dark.svg | Done |
| favicon | brand-mark/favicon.ico | Done |
| icon-180 | brand-mark/icon-180.png | Done |
| icon-192 | brand-mark/icon-192.png | Done |
| icon-512 | brand-mark/icon-512.png | Done |

## first-visit-illustration — illustration

**Source:** Stitch project MedClarity (`projects/17458754848807280155`) → Welcome screen; `screens/01-welcome.md` → Declared Assets; `branding.md` → Illustration Direction

**Prompt:**
```text
Flat vector illustration, 320 x 160 px, 2:1 landscape frame, transparent background, centered composition. Geometric line art with flat two-tone fills, no gradients, no shadows, no texture. On the left, a rounded microphone with a pale aqua #86D4CA fill and deep teal #0A4A45 bold outline sits inside a soft mint #E4F5F2 rounded backdrop shape, with a calm curved sound-wave arc beside it in medium teal #0F7A72 strokes. A dashed teal #0F7A72 arrow curves from the microphone toward the right, connecting it to a near-white #F5FAF9 rounded explanation card with a deep teal #0A4A45 bold outline. Inside the card, a pale aqua #86D4CA circle holds a medical cross, followed by short deep teal #0A4A45 text-free horizontal lines and finer teal #0F7A72 footer lines. Soft mint #E4F5F2 rounded backdrop shapes sit behind the composition; primary shapes use bold 4 px #0A4A45 strokes, forms use medium 3 px #0F7A72 strokes, and fine detail uses 2 px strokes with no detail thinner than 2 px at 320 x 160 px. Palette limited to #E4F5F2, #86D4CA, #0A4A45, #0F7A72, and #F5FAF9. No text, no letters, no numbers, no watermark, no logo, no people, no second scene.
```

| Slot | File | Status |
|---|---|---|
| master | first-visit-illustration/master.svg | Done |

## processing-motion — motion

**Source:** Stitch project MedClarity (`projects/17458754848807280155`) motion and design tokens; branding.md → Motion Direction, Design Character, Color Palette; screens/04-consultation-chat.md → Declared Assets, States

**Prompt:**
```text
Interactive Rive motion on a 512×512 transparent artboard, 30 fps, 90 frames, 3-second seamless ambient loop, centered with generous transparent margin. One transformation: five staggered rounded waveform bars in deep teal (#0A4A45), teal (#0F7A72), and light aqua (#86D4CA) settle in sequence into a softly rounded explanation card filled with near-white (#F5FAF9) and outlined in deep teal (#0A4A45), carrying three stacked horizontal lines and two small accent pills in pale gray-teal (#D5E2DF) and light aqua (#86D4CA); the card fades in, holds briefly, then fades out as the bars return to their starting pose so the first and last frames match exactly and the loop repeats with no visible jump. All motion uses cubic ease-out curve 0,0,0.58,1; calm, steady pacing with no bounce or overshoot. Locked-off flat front-on view; no camera movement, no zoom, no pan. Flat fills only using #0A4A45, #0F7A72, #86D4CA, #D5E2DF, and #F5FAF9; no gradients, glow, filters, grain, or texture. Silent, with no audio track. No text, letters, numbers, watermark, logos, or second subject. The static reduced-motion frame is the settled card pose: the rounded card with three complete horizontal lines and two accent pills, complete and balanced on its own. Author and build with the Rive CLI from the project source `.assets/processing-motion/rive/scene.rml` to the runtime slot `.assets/processing-motion/master.riv`.
```

| Slot | File | Status |
|---|---|---|
| master | processing-motion/master.riv | Done |

## empty-history-illustration — illustration

**Source:** Stitch project `projects/17458754848807280155` → History screen empty-state illustration; `docs/MedClarity/screens/05-history.md` → Declared Assets; `docs/MedClarity/branding.md` → Illustration Direction

**Prompt:**
```text
Flat vector empty-state illustration in a 2:1 landscape frame, 280 × 140 px. Subject: a centered rounded consultation card drawn straight-on, with three short horizontal header lines near its top edge and two shorter footer lines near its bottom edge, set in front of a large soft mint circle that sits slightly left of center, with an aqua circle carrying a bold plus mark overlapping the card's right edge. One idea: no consultation saved yet, with the plus badge pointing toward starting a new one. Calm, uncluttered composition with generous margin around the shapes, no people, no additional objects.

Style: geometric line art with flat fills. Bold 3 px outline in deep teal #0A4A45 around the card; medium 2 px strokes for the header lines and plus mark in deep teal #0A4A45; footer lines in teal #0F7A72; rounded caps and joins on every stroke; no detail thinner than 2 px. Flat fills only: soft mint #E4F5F2 for the backdrop circle, near-white #F5FAF9 for the card, aqua #86D4CA for the plus circle. Crisp clean vector edges, transparent background.

Output hygiene: no text, no letters, no numbers, no labels, no watermark, no gradients, no drop shadows, no photographic texture, no second subject.
```

| Slot | File | Status |
|---|---|---|
| master | empty-history-illustration/master.svg | Done |
