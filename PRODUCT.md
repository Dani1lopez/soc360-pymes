# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Primary visitor of the public landing: recruiters and technical hiring reviewers.** SOC360-PyMEs is a portfolio project. The landing exists to show it to them.
- **Audience the product addresses in its own voice: small and medium businesses (PyMEs) in Spanish-speaking markets.** The landing presents SOC360 as a real product for PyMEs. A recruiter judges it by how convincing and polished that product looks.
- **Roles inside the app:** viewer < analyst < admin < superadmin, scoped per tenant.

## Product Purpose

SOC360-PyMEs is evolving from a multi-tenant SMB vulnerability platform into a **supply-chain trust network**: the sealed security maintenance logbook for an SMB. It helps companies verify their own security posture, prove it to customers, insurers, and partners with tamper-evident dated evidence (without issuing certificates or scores), and monitor the commercial chain between businesses where impersonation fraud enters.

Success for the landing: a visitor understands what the product does within seconds, trusts it as a serious product, and enters the demo.

## Positioning

Verifiable security operations and supply-chain trust for SMBs and their IT providers, organised in four layers: **verify** (asset ownership before scanning, network scans prioritised by real exploitation with EPSS/KEV, email posture), **prove** (dated, signed, hash-chained evidence with a public verifier and an evidence-cited questionnaire copilot), **share** (consented trust profiles, supplier panel, cascade alerts, remediation agreements) and **defend as a network** (lookalike domains, IBAN checks, shared fraud indicators: the "SOC de cadena"). All of it rests on strict per-company isolation in the database (PostgreSQL Row-Level Security) and fails closed when a dependency is down. It never claims to be a 24/7 analyst SOC or a certification body.

## Operating Context

- The public landing lives at `/`; the authenticated app moves to `/app` (user decision, 2026-12-01).
- Primary call to action: **"Probar la demo"**, which enters `/app` with the documented demo login seeded by `scripts/demo_bootstrap.py`. There is no public sign-up, and the backend must not change for the landing.
- App flow: Assets -> Scans -> Vulnerabilities -> Reports, plus Dashboard, Users and Settings (8 pages).

## Capabilities and Constraints

Confirmed capabilities (F00–F12 + F14 merged on `main`):
- JWT authentication with refresh rotation, login lockout, rate limiting, security headers.
- Multi-tenant isolation with PostgreSQL RLS. Four plans by asset limit: Free (10), Starter (25), Pro (100), Enterprise (500).
- Role-based access control (viewer, analyst, admin, superadmin).
- Asset ownership verification (`declaration`, `dns_txt`, `http_file`) enforced before active scanning.
- Network scans with Nmap through Celery workers; parse, deduplicate and persist findings.
- Optional LLM enrichment of vulnerabilities (off by default), with 10 supported providers.
- Dashboard metrics and reports.
- Append-only audit log (F01), EPSS + CISA KEV prioritization (F02), and email posture verification for SPF, DKIM, DMARC (F03).
- Tamper-evident, Ed25519-signed, hash-chained evidence packs (F04) and public transparency log / verifier at `/verificar` (F05).
- Consented supply-chain sharing, trust profiles, supplier panel, cascade alerts, and bilateral remediation agreements with MTTR tracking (F06–F08, F10).
- Collective supply-chain defense: lookalike domain detection, HMAC-protected IBAN verification, and privacy-preserving fraud indicators (F09).
- Multi-client console for IT providers with scoped `X-Acting-Tenant` delegation (F11) and evidence-cited AI questionnaire copilot with SME controls catalog (F12).

Optional / future capabilities:
- Public Trust Center & 4th-party dependencies (F13, optional pending approval).
- Real-time log ingestion / WebSockets (not built; never presented as available).

Constraints:
- No public sign-up endpoint exists. Do not promise self-service registration.
- SOC360 never issues certificates, grades, or global numeric scores; never publishes company data without consent; is not a 24/7 analyst SOC; and does not replace an auditor or legal counsel.
- Only the optional / future capabilities listed above (F13 Trust Center, real-time monitoring, log ingestion, anomaly detection) are **not built**. The landing must not present them as available.
- Prices: the four plans are shown with their asset limits only, **without prices**, until prices are decided.
- UI language: Spanish (`<html lang="es">`).
- Stack: React 18, TypeScript, Vite, Tailwind 4, TanStack Router (frontend/).

## Brand Commitments

- Name: **SOC360 PyMEs**.
- Landing copy in plain Spanish that a non-technical business owner understands.

## Evidence on Hand

- Real screenshots of the app with seeded demo data (`scripts/demo_bootstrap.py`) may be used.
- Plan names and asset limits (above).
- Open source under the MIT license.
- **None:** no customers, logos, testimonials, case studies, usage numbers or press. Never fabricate them.

## Product Principles

1. Truth over hype: claim only what the product does today.
2. Plain language first: explain security outcomes, not jargon.
3. Show the real product: real screens and demo data beat abstract illustration.
4. One clear path: every surface leads to the demo.

## Accessibility & Inclusion

- WCAG 2.2 AA contrast and keyboard access.
- Respect `prefers-reduced-motion`, with a static fallback for any 3D scene and for low-power mobile devices.
- Colors friendly to everyone and every sector (user request, feature doc S2).
