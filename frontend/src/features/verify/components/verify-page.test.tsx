import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as transparencyApi from "../api/transparency-api";
import { VerifyPage } from "./verify-page";

vi.mock("../api/transparency-api", () => ({
  fetchLatestTreeHead: vi.fn(),
  fetchInclusionProof: vi.fn(),
}));

async function sha256Hex(text: string): Promise<string> {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(buf))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

describe("VerifyPage (/verificar)", () => {
  beforeEach(() => {
    vi.mocked(transparencyApi.fetchLatestTreeHead).mockRejectedValue(new Error("no head"));
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("rejects files larger than 10 MB", async () => {
    render(<VerifyPage />);
    const input = screen.getByLabelText(/selecciona o arrastra/i);
    const bigFile = new File(["x"], "huge.json", { type: "application/json" });
    Object.defineProperty(bigFile, "size", { value: 10 * 1024 * 1024 + 1 });

    fireEvent.change(input, { target: { files: [bigFile] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("10 MB");
  });

  it("shows CLI fallback when browser lacks Web Crypto Ed25519", async () => {
    vi.spyOn(crypto.subtle, "importKey").mockRejectedValue(new DOMException("NotSupportedError"));

    render(<VerifyPage />);
    const input = screen.getByLabelText(/selecciona o arrastra/i);
    const bundle = {
      spec_version: "1.0",
      tenant_id: "t1",
      keys: [],
      records: [],
    };
    const file = new File([JSON.stringify(bundle)], "bundle.json", {
      type: "application/json",
    });

    fireEvent.change(input, { target: { files: [file] } });
    expect(await screen.findByText(/no soporta Ed25519/i)).toBeInTheDocument();
  });

  it("verifies a valid bundle and detects a tampered payload", async () => {
    const payload = { domain: "pyme.es" };
    const payloadHash = await sha256Hex('{"domain":"pyme.es"}');
    const prevHash = "0".repeat(64);
    const observedAt = "2026-12-01T10:00:00Z";
    const recordHash = await sha256Hex(
      `1|ownership_verified|${payloadHash}|${prevHash}|${observedAt}`,
    );

    const rootBuf = await crypto.subtle.digest(
      "SHA-256",
      new Uint8Array([
        0x00,
        ...Array.from({ length: 32 }, (_, idx) =>
          parseInt(recordHash.slice(idx * 2, idx * 2 + 2), 16),
        ),
      ]),
    );
    const rootHash = Array.from(new Uint8Array(rootBuf))
      .map((b) => b.toString(16).padStart(2, "0"))
      .join("");

    vi.mocked(transparencyApi.fetchLatestTreeHead).mockResolvedValue({
      tree_size: 1,
      root_hash: rootHash,
      signed_at: "2026-12-01T10:05:00Z",
      signature: "sig",
      key_id: "k1",
      public_key: null,
    });
    vi.mocked(transparencyApi.fetchInclusionProof).mockResolvedValue({
      record_hash: recordHash,
      tree_size: 1,
      leaf_index: 0,
      hashes: [],
      root_hash: rootHash,
    });

    vi.spyOn(crypto.subtle, "importKey").mockResolvedValue({} as CryptoKey);
    vi.spyOn(crypto.subtle, "verify").mockResolvedValue(true);

    const validBundle = {
      spec_version: "1.0",
      tenant_id: "t1",
      keys: [
        {
          key_id: "k1",
          public_key: btoa("a".repeat(32)),
          status: "active",
        },
      ],
      records: [
        {
          seq: 1,
          kind: "ownership_verified",
          subject: "pyme.es",
          observed_at: observedAt,
          payload,
          payload_hash: payloadHash,
          prev_hash: prevHash,
          record_hash: recordHash,
          signature: btoa("s".repeat(64)),
          key_id: "k1",
        },
      ],
    };

    render(<VerifyPage />);
    const input = screen.getByLabelText(/selecciona o arrastra/i);

    const okFile = new File([JSON.stringify(validBundle)], "ok.json", {
      type: "application/json",
    });
    fireEvent.change(input, { target: { files: [okFile] } });
    expect(await screen.findByText(/Paquete íntegro: 1 evidencia/i)).toBeInTheDocument();

    // Tamper payload
    const badBundle = structuredClone(validBundle);
    const firstRec = badBundle.records[0];
    if (firstRec) {
      firstRec.payload.domain = "evil.es";
    }
    const badFile = new File([JSON.stringify(badBundle)], "bad.json", {
      type: "application/json",
    });
    fireEvent.change(input, { target: { files: [badFile] } });
    expect(
      await screen.findByText(/El paquete contiene evidencias alteradas o inválidas/i),
    ).toBeInTheDocument();
  });
});
