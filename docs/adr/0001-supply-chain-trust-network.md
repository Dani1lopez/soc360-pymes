# ADR-0001: Pivot SOC360 to a Supply-Chain Trust Network for SMBs

## Status

Accepted, 2026-12-01.

## Context

The current product scope (Nmap network scanning, vulnerability inventory, and a single-tenant dashboard) competes in a saturated market where established vendors (Intruder, Aikido, SOCRadar) offer free tiers and local Spanish scanners cost 49–149 EUR/month. Differentiating purely as another vulnerability scanner for small and medium businesses (PyMEs) is not viable.

Market and regulatory evidence gathered on 2026-12-01 shows a different set of pressures:

- **Primary pain point:** Impersonation and supply-chain fraud is the number-one security issue for Spanish SMBs (30.6% of business inquiries to INCIBE's 017 helpline in H1 2026), ahead of exposed network ports.
- **Contractual pressure:** Even though NIS2 is not yet transposed in Spain (the European Commission referred Spain to the CJEU on 2026-07-08), Article 21.2.d compels larger enterprises to verify their suppliers' security posture. Insurers and public tenders (ENS) increasingly demand dated security evidence from SMB suppliers.
- **Delivery channel:** 62.8% of SMBs outsource security operations to an IT service provider (MSP/consultancy) rather than running an internal security team.
- **Legal boundary for scanning:** Active scanning without verified authorization from the asset owner can constitute an offense under Article 197 bis of the Spanish Penal Code. The codebase already enforces verified domain/asset ownership before scanning (`app/modules/assets/ownership/gate.py`).
- **Unvalidated hypothesis:** Willingness to pay from SMBs or their IT providers has not yet been validated. User-led discovery interviews (5–10 SMBs / IT providers) are scheduled in parallel with this baseline.

## Decision

We will evolve SOC360 into a **supply-chain trust network** ("the sealed security maintenance logbook for an SMB"): a platform that proves a company's security posture to customers, insurers, and partners with tamper-evident dated evidence, while monitoring the commercial chain between businesses where impersonation fraud enters.

The architecture is organized into five incremental product layers, built in phases (F01–F14) so that every phase prior to network sharing (F01–F05) delivers standalone value to a single company:

1. **Verify (F02, F03):** Verified asset ownership, email posture (SPF, DKIM, DMARC), and vulnerability prioritization driven by real-world exploitation (EPSS and CISA KEV).
2. **Prove (F04, F05, F12):** Dated, cryptographically signed, hash-chained evidence packs, a public transparency log and verifier, and an AI questionnaire copilot grounded strictly in cited evidence.
3. **Share (F06, F07, F08, F10):** Consented trust profiles, a supplier security panel, cascade alerts across active relationships, and measurable remediation agreements (MTTR).
4. **Collective Defense (F09):** Lookalike domain monitoring and privacy-preserving shared fraud indicators (domains and HMAC-fingerprinted IBANs) with chain-wide warnings and dispute workflows.
5. **Channel (F11):** Multi-client console for IT providers managing multiple SMB tenants under explicit delegated authorization.

### What SOC360 Explicitly Is Not

- Not a certification body: it does not issue certificates, grades, or single aggregate security scores—only dated, verifiable evidence.
- Not a public rating agency: nothing about a company is published without explicit consent, and there are no public rankings.
- Not a 24/7 analyst-staffed SOC: detection is automated and collective.
- Not a substitute for an auditor or legal counsel.

## Alternatives Considered

- **24/7 Analyst-Staffed SOC (Managed Detection & Response):** Rejected. Staffing 24/7 analysts makes unit economics incompatible with SMB budgets and turns the product into a services business rather than software. Automated checks plus collective network signals fit the segment.
- **Phishing Simulation & Awareness Training:** Rejected. Heavily commoditized market with low switching barriers; it does not produce third-party verifiable evidence that satisfies supplier questionnaires, insurers, or ENS/NIS2 contractual clauses.
- **Credential Leak / Dark-Web Monitoring (e.g., HIBP, Shodan integrations):** Rejected. Introduces ongoing third-party API licensing costs and terms-of-service restrictions (HIBP and Shodan are excluded from the plan), generates reactive alert fatigue, and does not differentiate from free/bundled tools.
- **Microsoft 365 Posture Management as the Primary Product:** Rejected. Locks the product to a single vendor ecosystem, excludes heterogeneous SMB stacks, and fails to capture the cross-company supply-chain network effect.

## Consequences

### Product Invariants (Non-Negotiable)

Every subsequent phase must preserve these seven invariants:

1. A company never sees another company's data except through an active, consented sharing grant (F06), and only via dedicated shared projections—never base tenant tables.
2. Every sharing grant is revocable and takes effect on the very next request.
3. Signed evidence is immutable: corrections append a new evidence record that supersedes the previous one; existing records are never edited.
4. No product copy claims "certified", "secure", "approved", or assigns a global numeric grade; copy states "evidence as of `<date>`".
5. Every fraud or lookalike report is phrased as "suspicious" with factual reasons and a dispute mechanism—never "fraudulent".
6. No active scan runs against an asset without verified ownership (`app/modules/assets/ownership/gate.py`).
7. No AI-generated questionnaire answer reaches an external recipient without citing concrete evidence and receiving human approval.

### Trade-offs and Accepted Constraints

- **Positive:** Every early phase (audit log, EPSS/KEV, email posture, signed evidence, transparency log) delivers standalone value to a single tenant, mitigating the network chicken-and-egg problem before F06–F09.
- **Positive:** Strict separation between base tenant tables (PostgreSQL RLS) and consented projections minimizes cross-tenant blast radius.
- **Negative:** Cryptographic evidence and a public transparency log introduce signing key lifecycle obligations (key IDs, rotation, revocation) addressed in F04–F05.
- **Negative:** Handling fraud indicators (including IBANs of sole traders) and uploaded questionnaires introduces GDPR and prompt-injection risks, mitigated via HMAC fingerprinting, data minimization, retention limits, and strict data/instruction isolation (see [Threat Model](../security/threat-model.md)).
- **Dependency:** Legal terms of service, data processing agreements, and liability disclaimers remain outside engineering scope and require legal counsel review before commercial launch.

## Related Documents

- [Supply-Chain Trust Network Threat Model](../security/threat-model.md)
- [Baseline Audit and Initial State](../plan/estado-inicial.md)
- [Product Definition](../../PRODUCT.md)
