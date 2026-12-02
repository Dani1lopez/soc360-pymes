export interface BundleKey {
  key_id: string;
  public_key: string;
  status: string;
  revoked_at?: string | null;
}

export interface BundleRecord {
  seq: number;
  kind: string;
  subject: string;
  observed_at: string;
  payload: Record<string, unknown>;
  payload_hash: string;
  prev_hash: string;
  record_hash: string;
  signature: string;
  key_id: string;
  created_at?: string;
}

export interface EvidenceBundle {
  spec_version: string;
  tenant_id: string;
  records: BundleRecord[];
  keys: BundleKey[];
}

export interface RecordVerificationOutcome {
  seq: number;
  kind: string;
  subject: string;
  status: "valid" | "pending_seal" | "invalid";
  message: string;
}

export interface BundleVerificationReport {
  overall: "valid" | "pending_seal" | "invalid" | "unsupported_ed25519";
  summary: string;
  records: RecordVerificationOutcome[];
}

const GENESIS_PREV_HASH = "0".repeat(64);

function canonicalizeValue(value: unknown): string {
  if (value === null) return "null";
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "number") {
    if (!Number.isInteger(value)) {
      throw new Error("Non-integer numbers are not supported in canonical payloads");
    }
    return String(value);
  }
  if (typeof value === "string") return JSON.stringify(value);
  if (Array.isArray(value)) {
    return `[${value.map((item) => canonicalizeValue(item)).join(",")}]`;
  }
  if (typeof value === "object") {
    const obj = value as Record<string, unknown>;
    const keys = Object.keys(obj).sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
    return `{${keys.map((k) => `${JSON.stringify(k)}:${canonicalizeValue(obj[k])}`).join(",")}}`;
  }
  throw new Error(`Unsupported value type: ${typeof value}`);
}

function toHex(buf: ArrayBuffer): string {
  return Array.from(new Uint8Array(buf))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function fromHex(hex: string): Uint8Array {
  const bytes = new Uint8Array(hex.length / 2);
  for (let i = 0; i < bytes.length; i += 1) {
    bytes[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  }
  return bytes;
}

function fromBase64(b64: string): Uint8Array {
  const bin = atob(b64.trim());
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) {
    bytes[i] = bin.charCodeAt(i);
  }
  return bytes;
}

async function sha256Hex(data: Uint8Array): Promise<string> {
  const copy = new Uint8Array(data);
  const digest = await crypto.subtle.digest("SHA-256", copy.buffer);
  return toHex(digest);
}

function formatObservedAtZ(raw: string): string {
  return new Date(raw).toISOString().replace(".000Z", "Z");
}

export async function supportsWebCryptoEd25519(): Promise<boolean> {
  if (typeof crypto === "undefined" || !crypto.subtle) return false;
  try {
    const zeroKey = new Uint8Array(32);
    await crypto.subtle.importKey("raw", zeroKey.buffer, "Ed25519", false, ["verify"]);
    return true;
  } catch {
    return false;
  }
}

export async function verifyInclusionInBrowser(params: {
  recordHashHex: string;
  leafIndex: number;
  treeSize: number;
  hashesHex: string[];
  rootHashHex: string;
}): Promise<boolean> {
  const { recordHashHex, leafIndex, treeSize, hashesHex, rootHashHex } = params;
  if (treeSize <= 0 || leafIndex < 0 || leafIndex >= treeSize) return false;

  const leafBytes = fromHex(recordHashHex);
  const leafInput = new Uint8Array(1 + leafBytes.length);
  leafInput[0] = 0x00;
  leafInput.set(leafBytes, 1);
  let r = fromHex(await sha256Hex(leafInput));

  let fn = leafIndex;
  let sn = treeSize - 1;
  for (const pHex of hashesHex) {
    const p = fromHex(pHex);
    if (p.length !== 32 || sn === 0) return false;
    const nodeInput = new Uint8Array(65);
    nodeInput[0] = 0x01;
    if (fn % 2 === 1 || fn === sn) {
      nodeInput.set(p, 1);
      nodeInput.set(r, 33);
      r = fromHex(await sha256Hex(nodeInput));
      while (fn !== 0 && fn % 2 === 0) {
        fn >>= 1;
        sn >>= 1;
      }
    } else {
      nodeInput.set(r, 1);
      nodeInput.set(p, 33);
      r = fromHex(await sha256Hex(nodeInput));
    }
    fn >>= 1;
    sn >>= 1;
  }

  return sn === 0 && toHex(r.buffer as ArrayBuffer) === rootHashHex;
}

export function isEvidenceBundle(data: unknown): data is EvidenceBundle {
  if (typeof data !== "object" || data === null) return false;
  const obj = data as Record<string, unknown>;
  return Array.isArray(obj.records) && Array.isArray(obj.keys);
}

export async function verifyBundleLocally(
  bundle: EvidenceBundle,
  checkTransparency?: (recordHash: string) => Promise<"included" | "pending" | "invalid">,
): Promise<BundleVerificationReport> {
  const ed25519Supported = await supportsWebCryptoEd25519();
  if (!ed25519Supported) {
    return {
      overall: "unsupported_ed25519",
      summary:
        "Tu navegador no soporta Ed25519 en Web Crypto. Usa el verificador CLI (python scripts/verify_evidence.py bundle.json).",
      records: [],
    };
  }

  const keysById = new Map<string, BundleKey>();
  for (const k of bundle.keys) {
    keysById.set(k.key_id, k);
  }

  const encoder = new TextEncoder();
  const outcomes: RecordVerificationOutcome[] = [];
  let expectedPrev = GENESIS_PREV_HASH;
  let hasPending = false;
  let hasInvalid = false;

  for (let i = 0; i < bundle.records.length; i += 1) {
    const rec = bundle.records[i];
    if (!rec) continue;
    if (rec.seq === 1 && rec.prev_hash !== GENESIS_PREV_HASH) {
      hasInvalid = true;
      outcomes.push({
        seq: rec.seq,
        kind: rec.kind,
        subject: rec.subject,
        status: "invalid",
        message: "El primer registro no apunta al hash génesis.",
      });
      continue;
    }
    if (i > 0 && rec.prev_hash !== expectedPrev) {
      hasInvalid = true;
      outcomes.push({
        seq: rec.seq,
        kind: rec.kind,
        subject: rec.subject,
        status: "invalid",
        message: "Cadena rota: prev_hash no coincide con el registro anterior.",
      });
      continue;
    }

    const canonicalBytes = encoder.encode(canonicalizeValue(rec.payload));
    const payloadHash = await sha256Hex(canonicalBytes);
    if (payloadHash !== rec.payload_hash) {
      hasInvalid = true;
      outcomes.push({
        seq: rec.seq,
        kind: rec.kind,
        subject: rec.subject,
        status: "invalid",
        message: "El payload ha sido alterado (payload_hash no coincide).",
      });
      continue;
    }

    const preimage = `${rec.seq}|${rec.kind}|${payloadHash}|${rec.prev_hash}|${formatObservedAtZ(rec.observed_at)}`;
    const recordHash = await sha256Hex(encoder.encode(preimage));
    if (recordHash !== rec.record_hash) {
      hasInvalid = true;
      outcomes.push({
        seq: rec.seq,
        kind: rec.kind,
        subject: rec.subject,
        status: "invalid",
        message: "El hash del registro no coincide.",
      });
      continue;
    }

    const key = keysById.get(rec.key_id);
    if (!key) {
      hasInvalid = true;
      outcomes.push({
        seq: rec.seq,
        kind: rec.kind,
        subject: rec.subject,
        status: "invalid",
        message: `Falta la clave pública ${rec.key_id}.`,
      });
      continue;
    }

    const pubBytes = new Uint8Array(fromBase64(key.public_key));
    const sigBytes = new Uint8Array(fromBase64(rec.signature));
    const msgBytes = new Uint8Array(encoder.encode(recordHash));
    const cryptoKey = await crypto.subtle.importKey("raw", pubBytes.buffer, "Ed25519", false, [
      "verify",
    ]);
    const sigOk = await crypto.subtle.verify(
      "Ed25519",
      cryptoKey,
      sigBytes.buffer,
      msgBytes.buffer,
    );
    if (!sigOk) {
      hasInvalid = true;
      outcomes.push({
        seq: rec.seq,
        kind: rec.kind,
        subject: rec.subject,
        status: "invalid",
        message: "Firma Ed25519 inválida.",
      });
      continue;
    }

    expectedPrev = recordHash;

    if (checkTransparency) {
      const trStatus = await checkTransparency(recordHash);
      if (trStatus === "pending") {
        hasPending = true;
        outcomes.push({
          seq: rec.seq,
          kind: rec.kind,
          subject: rec.subject,
          status: "pending_seal",
          message: "Firma válida; pendiente de sellar (<10 min) en el registro de transparencia.",
        });
        continue;
      }
      if (trStatus === "invalid") {
        hasInvalid = true;
        outcomes.push({
          seq: rec.seq,
          kind: rec.kind,
          subject: rec.subject,
          status: "invalid",
          message: "Prueba de inclusión en el registro de transparencia inválida.",
        });
        continue;
      }
    }

    outcomes.push({
      seq: rec.seq,
      kind: rec.kind,
      subject: rec.subject,
      status: "valid",
      message: "Firma, cadena e inclusión verificadas.",
    });
  }

  if (hasInvalid) {
    return {
      overall: "invalid",
      summary: "El paquete contiene evidencias alteradas o inválidas.",
      records: outcomes,
    };
  }
  if (hasPending) {
    return {
      overall: "pending_seal",
      summary: "Evidencias válidas; algunas están pendientes de sellar (<10 min).",
      records: outcomes,
    };
  }
  return {
    overall: "valid",
    summary: `Paquete íntegro: ${outcomes.length} evidencia(s) verificada(s).`,
    records: outcomes,
  };
}
