import { apiFetch } from "@/api/client";
import type { InclusionProofResponse, SignedTreeHeadResponse } from "@/api/schema";

export function fetchLatestTreeHead(signal?: AbortSignal): Promise<SignedTreeHeadResponse> {
  return apiFetch<SignedTreeHeadResponse>("/transparency/head", { signal });
}

export function fetchInclusionProof(
  recordHash: string,
  treeSize: number,
  signal?: AbortSignal,
): Promise<InclusionProofResponse> {
  const params = new URLSearchParams({
    record_hash: recordHash,
    tree_size: String(treeSize),
  });
  return apiFetch<InclusionProofResponse>(`/transparency/proof/inclusion?${params.toString()}`, {
    signal,
  });
}
