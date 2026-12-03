---
name: SOC360 PyMEs
description: The security inspection your company has never passed.
colors:
  paper: "#eef1ec"
  paper-top: "#f7f9f6"
  paper-shade: "#d7dfd8"
  ground: "#e3e8e2"
  ink: "#14504a"
  ink-soft: "#3d6a64"
  carbon: "#f2b8c6"
  stamp: "#4b2e83"
  stamp-deep: "#3b2268"
  severity-critical: "#b42318"
  severity-high: "#9a3d0c"
  severity-medium: "#775600"
  severity-low: "#285a8a"
  severity-info: "#545f5a"
typography:
  display:
    fontFamily: "Archivo Variable, Archivo, ui-sans-serif, system-ui, sans-serif"
    fontSize: "clamp(2.4rem, 5.4vw, 4.6rem)"
    fontWeight: 780
    lineHeight: 0.95
    letterSpacing: "-0.025em"
    fontVariation: "'wdth' 78"
  headline:
    fontFamily: "Archivo Variable, Archivo, ui-sans-serif, system-ui, sans-serif"
    fontSize: "clamp(1.9rem, 3.6vw, 3rem)"
    fontWeight: 760
    lineHeight: 1
    letterSpacing: "-0.02em"
    fontVariation: "'wdth' 80"
  title:
    fontFamily: "Archivo Variable, Archivo, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 720
    fontVariation: "'wdth' 85"
  body:
    fontFamily: "Archivo Variable, Archivo, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 400
    lineHeight: 1.55
  label:
    fontFamily: "Azeret Mono, ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "0.75rem"
    fontWeight: 600
    letterSpacing: "0.05em"
rounded:
  none: "0px"
spacing:
  gutter: "clamp(1rem, 3vw, 2.5rem)"
  margin-column: "4.5rem"
  grid: "2rem"
components:
  button-stamp:
    backgroundColor: "{colors.stamp}"
    textColor: "#ffffff"
    typography: "{typography.label}"
    rounded: "{rounded.none}"
    padding: "0.7rem 1.4rem"
    height: "3rem"
  button-stamp-hover:
    backgroundColor: "{colors.stamp-deep}"
  button-outline:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "0 0.9rem"
    height: "2.75rem"
  severity-chip:
    textColor: "{colors.severity-critical}"
    typography: "{typography.label}"
    rounded: "{rounded.none}"
    padding: "0.05rem 0.4rem"
  ticket:
    backgroundColor: "{colors.carbon}"
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    height: "1.7rem"
  sheet:
    backgroundColor: "{colors.paper-top}"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "1.25rem 1.25rem 1rem 2rem"
---

# Design System: SOC360 PyMEs

Scope: today this system lives in the public landing (`frontend/src/features/landing/`, tokens in `landing.css` under `.landing`). The authenticated app still uses its older look; block B of the redesign adapts this system to it.

## Overview

**Creative North Star: "La revisión"**

The page is a vehicle inspection line (ITV) printed on form paper. A company's network goes through four stations (Inventario, Escaneo, Defectos, Informe), an inspection sheet fills in with graded defects, and the result is stamped. Every visual choice comes from that object: ruled paper, one ink, a carbon copy, a rubber stamp, and severity colours that read like an inspector's grades.

It is calm and exact rather than loud. It looks like a document a serious company would hand you, not like a security dashboard with glowing shields. Density is moderate: generous paper, tight labels, numbers set in mono.

Rejected on purpose: dark "hacker" palettes, neon, shields and padlocks, gradients, glassmorphism, rounded SaaS cards, stock photography of people at laptops.

**Key Characteristics:**
- Ruled form paper as the ground (a 2rem grid at 7% ink).
- One ink (deep teal) for all text and rules.
- Pink only as the carbon copy, violet only as the stamp.
- Square corners everywhere.
- A numbered margin column, like a printed form.
- Archivo condensed for words, Azeret Mono for labels, numbers and data.

## Colors

Paper and one ink. Pink and violet each have one job, and every other hue belongs to a severity level.

### Primary
- **Inspection Ink** (#14504a): all body text, headings, rules, borders and the logo. 8.1:1 on Paper.
- **Soft Ink** (#3d6a64): secondary text and inactive stations. 5.35:1 on Paper, the lowest contrast allowed for text.

### Secondary
- **Carbon Pink** (#f2b8c6): the carbon copy. Finding tickets and the gantry's scan plane. Never text, never a background for a whole block.

### Tertiary
- **Stamp Violet** (#4b2e83): the rubber stamp. The main call to action ("Probar la demo"), the "Revisado" verdict and the focus outline. Hover deepens to **Stamp Violet Deep** (#3b2268).

### Neutral
- **Form Paper** (#eef1ec): page background.
- **Sheet Paper** (#f7f9f6): the inspection sheet and raised surfaces.
- **Paper Shade** (#d7dfd8) and **Ground** (#e3e8e2): drawing faces and the ground plane of the scene.

### Severity
Matches the app's real levels (Crítica, Alta, Media, Baja, Informativa). All pass 5.7:1 on Paper.
- **Critical** (#b42318), **High** (#9a3d0c), **Medium** (#775600), **Low** (#285a8a), **Info** (#545f5a).

### Named Rules
**The One Ink Rule.** Text and rules use Inspection Ink or Soft Ink only. A new colour for text needs a severity meaning.

**The Stamp Rule.** Violet appears where something is approved or must be acted on: the main CTA, the verdict, focus. One stamp-coloured action per screen.

## Typography

**Display Font:** Archivo Variable (fallback ui-sans-serif, system-ui), self-hosted through Fontsource.
**Label/Mono Font:** Azeret Mono 400 and 600 (fallback ui-monospace).

**Character:** a condensed grotesque that reads like the heading of an official form, paired with a mono that reads like the data an inspector writes in the boxes.

### Hierarchy
- **Display** (780, clamp(2.4rem, 5.4vw, 4.6rem), line-height 0.95, width 78%): the hero headline only.
- **Headline** (760, clamp(1.9rem, 3.6vw, 3rem), line-height 1, width 80%): section headings and the closing line.
- **Title** (720, 1.25rem, width 85%): station titles and the sheet title.
- **Body** (400, 1.0625rem, line-height 1.55): paragraphs, lede at up to 34ch.
- **Label** (Azeret Mono 600, 0.75rem, 0.05em tracking, uppercase for chips): chips, tickets, metadata, nav links (0.8125rem).

### Named Rules
**The 12px Floor Rule.** No visible text under 0.75rem (12px), including metadata and disclaimers.

**The Mono-for-Data Rule.** Numbers, hosts, ports, times and labels go in Azeret Mono; sentences never do.

## Layout

A continuous form, not a stack of cards. A 4.5rem numbered margin column runs down the left of every section (section numbers 02, 03…), with a gutter of clamp(1rem, 3vw, 2.5rem). The background grid is 2rem.

The hero is one inspection line: station rail, scene and sheet side by side, ruled top and bottom.

Breakpoints:
- **Below 60rem:** the rail becomes a four-column strip above the scene, the sheet goes under it, and the 3D scene is not loaded (static SVG drawing instead).
- **Below 40rem:** the rail is 2×2, the sheet header stacks, tables collapse to labelled rows.

Tap targets are at least 2.75rem (44px) for primary links and buttons, and at least 24px for inline nav links.

## Elevation & Depth

Flat. There are no shadows. Depth comes from paper layers (Form Paper under Sheet Paper), 1px ink rules, and the isometric drawing of the office. The only 3D is the scene itself.

### Named Rules
**The Paper-Not-Plastic Rule.** No box-shadow, blur or glow. Separate surfaces with a rule or a paper tone.

## Shapes

Square corners everywhere (radius 0). Borders are 1px Inspection Ink, 1.5–2px for chips, pins and the stamp. Two recurring silhouettes: the **ticket** (notched ends, `clip-path: polygon(0 0, 100% 0, 88% 50%, 100% 100%, 0 100%, 12% 50%)`) and the **perforated edge** of the sheet (a column of paper-coloured dots). Stamps sit slightly rotated: the CTA at -1.5deg, the verdict at -6deg.

## Components

### Buttons
- **Stamp (primary):** Stamp Violet fill, white Azeret Mono 600 uppercase, 2px border plus an inset 1px outline at -6px (a stamp's double rule), 3rem tall, rotated -1.5deg. Hover straightens it to 0deg and deepens to #3b2268 (180ms, cubic-bezier(0.2, 0.8, 0.2, 1)).
- **Outline ("Entrar" in the nav):** 1px ink border, mono 0.8125rem, 2.75rem tall; hover fills with ink.
- **Text link:** mono, ink underline offset 0.3em; 2.75rem tall hit area.
- **Focus:** 2px Stamp Violet outline, 3px offset, on every focusable element.

### Chips
- **Severity chip:** transparent background, 1.5px border and text in the severity colour, mono 600 0.75rem uppercase.

### Cards / Containers
- There are no cards. Content sits in ruled grids and tables on paper. The inspection sheet is the one raised surface: Sheet Paper, 1px ink rule on the binding side, perforated edge.

### Navigation
- Top bar on Form Paper with a 1px ink rule below. Logo (sticker mark plus wordmark) on the left, mono section links, outline "Entrar" on the right. Below 40rem the section links fold into an outline "Menú" button beside "Entrar" (same style, 2.75rem tall); it opens a full-width panel under the bar with one ruled row per link (2.75rem tall), closes on Escape (focus back to the button) or when a link is chosen, and announces its state with `aria-expanded`.

### Inspection Sheet (signature)
- Header: title, then "Empresa" and "Equipos" as a definition list in mono.
- Findings list (`aria-live="polite"`): carbon ticket number, severity chip, finding title, mono origin line (host · port · time).
- Footer: "Revisado" stamp that drops in (opacity and scale 1.4 → 1, 220ms) when the report phase starts, and "Datos de ejemplo." disclaimer.

### Inspection Scene (signature)
- three.js, orthographic camera, line-drawn office under a gantry with a Carbon Pink scan plane. Loaded only on screens 60rem and wider, with motion allowed and WebGL available; otherwise a static SVG drawing with the same geometry.
- Plays once (12 s: inventory 0–2 s, scan 2–6 s, findings 6–9 s, report 9–12 s), then rests on the stamped sheet. "Saltar animación" while it runs, "Repetir revisión" after.

## Do's and Don'ts

### Do:
- **Do** set every surface on Form Paper (#eef1ec) with the 2rem ruled grid.
- **Do** keep text in Inspection Ink (#14504a) or Soft Ink (#3d6a64).
- **Do** use Azeret Mono for numbers, hosts, ports and labels.
- **Do** keep one Stamp Violet action per screen.
- **Do** show the final, stamped state without motion when `prefers-reduced-motion` is set.
- **Do** keep severity colours tied to the app's five real levels.

### Don't:
- **Don't** round corners or add shadows, blurs or gradients.
- **Don't** use Carbon Pink for text or large fills.
- **Don't** use dark "hacker" themes, neon, shields or padlock imagery.
- **Don't** set visible text under 12px.
- **Don't** loop the hero animation; it plays once and rests.
