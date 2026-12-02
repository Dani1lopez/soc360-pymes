# Catálogo de controles SOC360 (PyMEs)

Catálogo de controles orientado a PyMEs con mapeo a identificadores oficiales de **NIS2 (art. 21.2 a–j)**, **ENS (RD 311/2022, Anexo II)** e **ISO/IEC 27001:2022 (Anexo A)**. Las descripciones son propias de SOC360.

- Los controles con `evidencias técnicas` se respaldan con registros firmados F04 (`ownership_verified`, `scan_completed`, `email_posture_checked`, `kev_exposure`, `vulnerability_status_changed`).
- Los controles `declarables` permiten al administrador registrar una autodeclaración (`self_declaration`), que se muestra siempre como **"Declarado"**, nunca como **"Verificado"**.

| ID | Control | NIS2 | ENS | ISO 27001:2022 | Evidencias / Declarable |
|---|---|---|---|---|---|
| `ctrl-asset-inventory` | Inventario de activos digitales | `21.2.i` | `op.exp.1` | `A.5.9` | `ownership_verified` |
| `ctrl-domain-ownership` | Verificación de titularidad de dominios | `21.2.f` | `op.exp.1` | `A.5.9` | `ownership_verified` |
| `ctrl-vuln-scanning` | Análisis periódico de vulnerabilidades | `21.2.e` | `op.exp.4`, `op.mon.1` | `A.8.8` | `scan_completed` |
| `ctrl-kev-prioritization` | Priorización de vulnerabilidades explotadas (KEV/EPSS) | `21.2.e` | `op.exp.4` | `A.8.8` | `kev_exposure`, `vulnerability_status_changed` |
| `ctrl-vuln-remediation` | Gestión y cierre de vulnerabilidades | `21.2.e` | `op.exp.4` | `A.8.8` | `vulnerability_status_changed` |
| `ctrl-email-spf` | Autenticación de correo saliente (SPF) | `21.2.g` | `mp.com.2` | `A.8.20` | `email_posture_checked` |
| `ctrl-email-dkim-dmarc` | Firma DKIM y política DMARC | `21.2.g`, `21.2.h` | `mp.com.2` | `A.8.20`, `A.8.24` | `email_posture_checked` |
| `ctrl-mfa-access` | Autenticación multifactor (MFA) | `21.2.j` | `op.acc.2` | `A.8.5` | Declarable |
| `ctrl-password-policy` | Política de contraseñas y credenciales | `21.2.i` | `op.acc.2` | `A.5.17` | Declarable |
| `ctrl-least-privilege` | Principio de mínimo privilegio y RBAC | `21.2.i` | `op.acc.4` | `A.5.15`, `A.5.18` | Declarable |
| `ctrl-access-review` | Revisión periódica de accesos y bajas | `21.2.i` | `op.acc.5` | `A.5.18`, `A.6.5` | Declarable |
| `ctrl-backups-offline` | Copias de seguridad periódicas y aisladas | `21.2.c` | `mp.si.2` | `A.8.13` | Declarable |
| `ctrl-backup-restore-test` | Pruebas periódicas de restauración | `21.2.c` | `op.cont.3` | `A.8.13` | Declarable |
| `ctrl-continuity-plan` | Plan de continuidad de negocio y recuperación | `21.2.c` | `op.cont.1`, `op.cont.2` | `A.5.29`, `A.5.30` | Declarable |
| `ctrl-incident-response` | Procedimiento de respuesta a incidentes | `21.2.b` | `op.exp.7` | `A.5.24`, `A.5.26` | Declarable |
| `ctrl-security-policy` | Política de seguridad de la información | `21.2.a` | `org.1`, `org.2` | `A.5.1` | Declarable |
| `ctrl-risk-analysis` | Análisis y gestión de riesgos | `21.2.a` | `op.pl.1` | `A.5.7` | Declarable |
| `ctrl-security-training` | Formación y concienciación del personal | `21.2.g` | `mp.per.3` | `A.6.3` | Declarable |
| `ctrl-supplier-security` | Evaluación de seguridad de proveedores | `21.2.d` | `op.ext.1` | `A.5.19`, `A.5.21` | Declarable |
| `ctrl-supplier-sla` | Cláusulas de seguridad y SLA con proveedores | `21.2.d` | `op.ext.2` | `A.5.20` | Declarable |
| `ctrl-encryption-transit` | Cifrado de comunicaciones en tránsito | `21.2.h` | `mp.com.1`, `mp.com.2` | `A.8.24` | Declarable |
| `ctrl-encryption-rest` | Cifrado de datos en reposo | `21.2.h` | `mp.info.3` | `A.8.24` | Declarable |
| `ctrl-endpoint-protection` | Protección antimalware en equipos (EDR/AV) | `21.2.e` | `op.exp.5`, `mp.eq.1` | `A.8.7` | Declarable |
| `ctrl-os-patching` | Actualización de sistemas y software | `21.2.e` | `op.exp.4` | `A.8.8`, `A.8.19` | `kev_exposure` + Declarable |
| `ctrl-audit-logging` | Registro de actividad y auditoría | `21.2.b`, `21.2.f` | `op.exp.8` | `A.8.15` | `scan_completed`, `vulnerability_status_changed` + Declarable |
| `ctrl-monitoring-alerts` | Monitorización y alertas de seguridad | `21.2.b`, `21.2.f` | `op.mon.2` | `A.8.16` | `kev_exposure` + Declarable |
| `ctrl-network-segmentation` | Segmentación de red y cortafuegos | `21.2.a` | `mp.com.1` | `A.8.22` | Declarable |
| `ctrl-secure-dev` | Desarrollo y mantenimiento seguro | `21.2.e` | `mp.sw.1`, `mp.sw.2` | `A.8.25`, `A.8.28` | Declarable |
| `ctrl-cloud-security` | Configuración segura de servicios en la nube | `21.2.a`, `21.2.d` | `op.nub.1` | `A.5.23` | Declarable |
| `ctrl-physical-security` | Seguridad física de oficinas y equipos | `21.2.a` | `mp.if.1`, `mp.if.2` | `A.7.1`, `A.7.2` | Declarable |
| `ctrl-data-retention` | Clasificación y retención de información | `21.2.a` | `mp.info.1`, `mp.si.4` | `A.5.12`, `A.8.10` | Declarable |
| `ctrl-effectiveness-review` | Evaluación periódica de eficacia | `21.2.f` | `op.mon.3` | `A.5.35`, `A.5.36` | `scan_completed`, `email_posture_checked` + Declarable |
