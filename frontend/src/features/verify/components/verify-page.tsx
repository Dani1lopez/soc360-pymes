import { useState } from "react";
import { ApiError } from "@/api/errors";
import { fetchInclusionProof, fetchLatestTreeHead } from "../api/transparency-api";
import {
  type BundleVerificationReport,
  isEvidenceBundle,
  verifyBundleLocally,
  verifyInclusionInBrowser,
} from "../lib/verify-bundle";

const MAX_BUNDLE_BYTES = 10 * 1024 * 1024; // 10 MB

export function VerifyPage() {
  const [report, setReport] = useState<BundleVerificationReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleFile(file: File | undefined): Promise<void> {
    if (!file) return;
    setError(null);
    setReport(null);

    if (file.size > MAX_BUNDLE_BYTES) {
      setError("El archivo supera el límite máximo de 10 MB.");
      return;
    }

    setLoading(true);
    try {
      const text = await file.text();
      const parsed: unknown = JSON.parse(text);
      if (!isEvidenceBundle(parsed)) {
        setError("El archivo no tiene el formato de un paquete de evidencias SOC360.");
        return;
      }

      let head: { tree_size: number; root_hash: string } | null = null;
      try {
        head = await fetchLatestTreeHead();
      } catch (err) {
        if (!(err instanceof ApiError && err.status === 404)) {
          head = null;
        }
      }

      const result = await verifyBundleLocally(parsed, async (recordHash) => {
        if (!head || head.tree_size === 0) return "pending";
        try {
          const proof = await fetchInclusionProof(recordHash, head.tree_size);
          const ok = await verifyInclusionInBrowser({
            recordHashHex: recordHash,
            leafIndex: proof.leaf_index,
            treeSize: proof.tree_size,
            hashesHex: proof.hashes,
            rootHashHex: head.root_hash,
          });
          return ok ? "included" : "invalid";
        } catch (err) {
          if (err instanceof ApiError && err.status === 404) {
            return "pending";
          }
          return "pending";
        }
      });

      setReport(result);
    } catch {
      setError("No se pudo leer o parsear el JSON del paquete de evidencias.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="mx-auto max-w-3xl space-y-6 px-4 py-10">
      <header className="space-y-2">
        <p className="font-mono text-xs tracking-wider text-muted-foreground uppercase">
          Verificador público
        </p>
        <h1 className="text-2xl font-semibold tracking-tight">Comprobar paquete de evidencias</h1>
        <p className="text-sm text-muted-foreground">
          La verificación de hashes, cadena y firmas Ed25519 se ejecuta localmente en tu navegador.
        </p>
      </header>

      <section className="rounded-lg border border-dashed border-border bg-card p-6">
        <label className="block space-y-2 text-sm font-medium" htmlFor="evidence-file-input">
          <span>Selecciona o arrastra un paquete JSON (máx. 10 MB)</span>
          <input
            id="evidence-file-input"
            type="file"
            accept=".json,application/json"
            className="block w-full text-sm text-muted-foreground"
            onChange={(e) => {
              void handleFile(e.target.files?.[0]);
            }}
          />
        </label>
      </section>

      {loading && <p className="text-sm text-muted-foreground">Verificando evidencias...</p>}

      {error && (
        <div
          role="alert"
          className="rounded-md border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive"
        >
          {error}
        </div>
      )}

      {report && (
        <section className="space-y-4 rounded-lg border border-border bg-card p-6">
          <div className="space-y-1">
            <h2 className="text-lg font-semibold">Resultado</h2>
            <p className="text-sm">{report.summary}</p>
          </div>
          {report.records.length > 0 && (
            <ul className="space-y-2">
              {report.records.map((rec) => (
                <li
                  key={rec.seq}
                  className="flex items-start justify-between gap-4 rounded-md border border-border p-3 text-sm"
                >
                  <div>
                    <p className="font-medium">
                      #{rec.seq} · {rec.kind} · {rec.subject}
                    </p>
                    <p className="text-xs text-muted-foreground">{rec.message}</p>
                  </div>
                  <span className="font-mono text-xs uppercase">{rec.status}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </main>
  );
}
