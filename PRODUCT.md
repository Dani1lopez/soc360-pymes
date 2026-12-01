# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Primary visitor of the public landing: recruiters and technical hiring reviewers.** SOC360-PyMEs is a portfolio project. The landing exists to show it to them.
- **Audience the product addresses in its own voice: small and medium businesses (PyMEs) in Spanish-speaking markets.** The landing presents SOC360 as a real product for PyMEs. A recruiter judges it by how convincing and polished that product looks.
- **Roles inside the app:** viewer < analyst < admin < superadmin, scoped per tenant.

## Product Purpose

SOC360-PyMEs is a multi-tenant "SOC as a Service" platform. PyMEs face the same cyber threats as large companies but cannot afford a 24/7 Security Operations Center. SOC360 gives them asset inventory, network scans (Nmap), vulnerability tracking, AI-assisted vulnerability analysis and reports, with each company isolated from the others.

Success for the landing: a visitor understands what the product does within seconds, trusts it as a serious product, and enters the demo.

## Positioning

Enterprise-grade security operations for companies without a security team: automated scans, AI-assisted explanation of findings, strict per-company isolation enforced in the database (PostgreSQL Row-Level Security), and resilience built in (fails closed when a dependency is down).

## Operating Context

- The public landing lives at `/`; the authenticated app moves to `/app` (user decision, 2026-12-01).
- Primary call to action: **"Probar la demo"**, which enters `/app` with the documented demo login seeded by `scripts/demo_bootstrap.py`. There is no public sign-up, and the backend must not change for the landing.
- App flow: Assets -> Scans -> Vulnerabilities -> Reports, plus Dashboard, Users and Settings (8 pages).

## Capabilities and Constraints

Confirmed capabilities (README.md):
- JWT authentication with refresh rotation, login lockout, rate limiting, CSRF protection, security headers.
- Multi-tenant isolation with PostgreSQL RLS. Four plans by asset limit: Free (10), Starter (25), Pro (100), Enterprise (500).
- Role-based access control (viewer, analyst, admin, superadmin).
- Network scans with Nmap through Celery workers; parse, deduplicate and persist findings.
- Optional LLM enrichment of vulnerabilities (off by default), with 10 supported providers.
- Dashboard metrics and reports.

Constraints:
- No public sign-up endpoint exists. Do not promise self-service registration.
- Real-time monitoring, log ingestion, anomaly detection (F3), compliance agents (F5), email and PDF reports (F6) are **planned, not built**. The landing must not present them as available.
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
