---
version: 1
slug: "frontend-src-features-landing"
primary_target: "frontend/src/features/landing"
related_targets: []
---

# Surface brief: public landing (/)

Mode: Persuade. Primary visitor: recruiters; voice addresses PyME owners (see PRODUCT.md).
Action: "Probar la demo" (demo login, enters /app). Proof: real app screens with seeded demo data; plans with asset limits, no prices.
Constraints: no backend changes; no claims about planned features (F3, F5, F6); never imply official certification. User rejects: "que sea vea como las tipicas que hace las ia y ademas que no se explique bien el producto".
Build path: code-led (no image generation).

## Approved copy (A2, 2026-12-01)

Presented as a commercial product; no portfolio disclosure (user: "dejalo como si fuera un producto comercial").
Severity labels follow the app: Crítica, Alta, Media, Baja, Informativa. AI explanations are optional (enrichment off by default and in the demo).

1. Hero: "La revisión de seguridad que tu empresa nunca ha pasado." / "Revisamos cada equipo de tu red y ordenamos lo que está mal de más a menos grave." Actions: "Probar la demo" (primary), "Entrar".
2. Cómo funciona (3D office advances through 4 stations on scroll; each station shows a real app screenshot):
   - Inventario: "Apunta tus equipos: ordenadores, router, impresoras, servidores."
   - Escaneo: "Miramos qué puertas tiene abiertas cada equipo, como lo haría un atacante."
   - Defectos: "Cada fallo sale clasificado por gravedad, para que sepas qué va primero."
   - Informe: "Un resumen claro de lo encontrado. Si activas el análisis con IA, te explica cada fallo y cómo arreglarlo."
3. Qué incluye (form table, not cards): Equipos, Escaneos, Vulnerabilidades, Informes, Panel, Usuarios y permisos.
4. Por qué fiarse: "Los datos de tu empresa no se mezclan con los de nadie: lo impide la propia base de datos." / "Si algo falla, el sistema se cierra en vez de quedarse abierto." / "Cada persona ve solo lo que su puesto le permite." / link "Ver el código".
5. Planes: Free (10 equipos), Starter (25), Pro (100), Enterprise (500). No prices.
6. Cierre: "Pasa la revisión con una empresa de ejemplo." + "Probar la demo".
7. Footer: SOC360 PyMEs · código abierto (MIT) · GitHub.

## Direction contract

THESIS: The company goes through a security inspection line, like the Spanish ITV: every finding prints on an inspection sheet graded leve / grave / muy grave. Refuses the category default of a dark hero with a 3D globe or shield over icon cards.

OWN-WORLD: Cool form paper (#EEF1EC) printed in one teal-green ink (#14504A), carbon-copy pink (#F2B8C6), violet rubber stamp (#4B2E83), defect red (#C8261E). Perforated edges, form grids with numbered boxes, stamps, the windshield inspection sticker as the brand mark. Color appears only for severity. Raises: strict numbered margin column (from crane); origin ticket on every finding (from bazaar); paper plus one ink commitment (from ikeda); sticker mark legible at 16 px (from skate deck).

STORY: The visitor understands that SOC360 inspects every device of a small company, grades what it finds in plain words, explains how to fix it and keeps each company isolated; believes it is a serious product; presses "Probar la demo".

FIRST VIEWPORT: Left, a strict margin column with 4 numbered stations (Inventario, Escaneo, Defectos, Informe). Center, one continuous low-poly 3D office advancing under an inspection gantry whose beam scans it. Right, the inspection sheet filling in with graded findings and origin tickets. Headline set as the sheet's title block; "Probar la demo" is the final stamp, a real button, visible without scrolling.

FORM: La revisión (ITV inspection line and sheet), position 3 on the ordered list, seed:52e265cd9e711360.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
