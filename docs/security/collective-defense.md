# Defensa colectiva (F09): tratamiento de datos, retención y base legal propuesta

> **Aviso importante:** Este documento recoge el diseño técnico y la base legal propuesta para su **revisión por un abogado especialista en protección de datos**. No constituye asesoramiento legal ni sustituye el dictamen jurídico ni la Evaluación de Interés Legítimo (LIA) formal del responsable del tratamiento.

## 1. Finalidad del tratamiento

El módulo de defensa colectiva (`app/modules/collective_defense/`) tiene como única finalidad la **prevención del fraude por suplantación de identidad y desvío de pagos (BEC / fraude de facturas)** entre empresas conectadas en la red SOC360.

En cumplimiento del principio de limitación de la finalidad (RGPD art. 5.1.b), los datos tratados en este módulo **nunca se utilizan con fines comerciales, de perfilado ni de calificación crediticia**.

## 2. Categorías de datos y minimización

| Elemento | Qué se almacena | Qué NO se almacena |
|---|---|---|
| Dominios clon (`lookalike_findings`) | Dominio base, dominio candidato, técnica de permutación, presencia de registros DNS A/MX, origen (`dns`/`ct_log`/`both`), fechas y estado. | Contenido de sitios web, correos electrónicos ni datos de titulares de dominios (sin WHOIS). |
| IBAN verificados (`verified_ibans`) | Huella criptográfica `HMAC-SHA256(secreto, iban_normalizado)`, versión de clave (`key_version`), 4 últimos dígitos (`last4`), código de país y etiqueta opcional. | **Nunca se almacena el IBAN en claro** en base de datos, registros de auditoría ni logs de aplicación. |
| Comprobación de facturas (`POST /invoice-check`) | Registro de auditoría con proveedor consultado, resultado (`matched`, `mismatch`, `no_reference`), dominio del remitente y códigos de señal. | El IBAN introducido solo vive en memoria durante la petición HTTP y se descarta al finalizar. |
| Indicadores sospechosos (`fraud_indicators`) | Tipo (`domain` o `iban_hmac`), valor (dominio o HMAC-SHA256), motivo, peso de confianza, estado (`suspected`, `disputed`, `dismissed`) y caducidad. | No se almacenan nombres de personas físicas, facturas en PDF ni cuerpos de correo. |

## 3. Nota de seguridad sobre HMAC de IBAN

**Limitación criptográfica documentada honestamente:** el espacio de posibles números IBAN es relativamente acotado (por estructura de país, entidad y dígitos de control). Por tanto:

- **Sin el secreto HMAC (`IBAN_HMAC_SECRET`)**, la huella protege contra la recuperación del IBAN a partir de un volcado de base de datos.
- **Quien obtuviera el secreto HMAC** podría recuperar IBANs por fuerza bruta sobre el espacio de cuentas posibles.
- **Mitigaciones aplicadas:**
  1. El secreto reside exclusivamente en variables de entorno del servidor (`Settings.IBAN_HMAC_SECRET`) y nunca se expone al cliente ni se registra en logs.
  2. El esquema soporta rotación mediante `key_version` almacenado en cada fila de `verified_ibans`.
  3. El endpoint `/invoice-check` aplica un límite de **30 consultas por hora por usuario** para impedir su uso como oráculo de enumeración.
  4. Solo los clientes con una **relación activa** con el proveedor pueden comprobar IBANs frente a ese proveedor.

## 4. Base legal propuesta (para revisión legal)

- **Interés legítimo (RGPD art. 6.1.f y Considerando 47):** el Considerando 47 del RGPD reconoce expresamente que el tratamiento de datos personales estrictamente necesario para la prevención del fraude constituye un interés legítimo del responsable.
- **IBAN de autónomos / personas físicas (criterio AEPD):** un IBAN asociado a una persona física o empresario individual tiene la consideración de dato personal. Su tratamiento mediante HMAC con secreto en servidor, sin almacenamiento en claro, con acceso restringido a relaciones comerciales directas y con vía de disputa busca cumplir los principios de necesidad, proporcionalidad y minimización exigidos por la AEPD.
- **Garantías frente a acusaciones infundadas (Invariante 5):**
  - El producto nunca etiqueta un dominio ni una cuenta como "fraudulento"; siempre se formula como **"sospechoso"** con motivos explícitos.
  - No existe bloqueo automático de pagos ni de correos.
  - Cualquier dominio verificado como propio por un tenant se descarta automáticamente si alguien intenta reportarlo, notificando al titular.
  - Todo indicador dispone de una **vía de disputa** (`POST /indicators/{id}/dispute`) que retira inmediatamente el indicador de las vistas de sospechosos.

## 5. Plazos de retención

- **Indicadores sospechosos (`fraud_indicators`):** caducidad automática por defecto a los **180 días** desde su creación (`expires_at`).
- **IBAN retirados (`verified_ibans`):** cuando un proveedor cambia de banco, el IBAN antiguo se marca con `retired_at` y deja de usarse en comprobaciones de facturas.
- **Hallazgos de dominios clon (`lookalike_findings`):** se conservan mientras el dominio base permanezca activo en el tenant o hasta que el administrador los descarte.

## 6. Acciones pendientes para el equipo legal

1. Formalizar la Evaluación de Interés Legítimo (LIA) para el tratamiento de huellas HMAC de IBAN de autónomos.
2. Incorporar la cláusula informativa de prevención de fraude en la política de privacidad y en los términos de servicio de la red SOC360.
3. Validar el plazo de conservación de 180 días para indicadores y el procedimiento de resolución de disputas.
