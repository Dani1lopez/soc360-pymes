import { screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { currentUserQueryKey } from "@/features/auth";
import { makeAsset, assetList } from "@/test/fixtures/assets";
import { makeScan, scanList } from "@/test/fixtures/scans";
import { makeUser } from "@/test/fixtures/auth";
import { makeVulnerability, vulnerabilityList } from "@/test/fixtures/vulnerabilities";
import { server } from "@/test/msw";
import { renderShell } from "@/test/render";
import { VulnerabilitiesPage } from "./vulnerabilities-page";

function stubCommon() {
  const user = makeUser({ role: "admin" });
  const asset = makeAsset();
  const scan = makeScan({ asset_id: asset.id });
  server.use(
    http.get("/api/v1/users/me", () => HttpResponse.json(user)),
    http.get("/api/v1/assets/", () => HttpResponse.json(assetList([asset]))),
    http.get("/api/v1/scans/", () => HttpResponse.json(scanList([scan]))),
  );
  return { user, asset, scan };
}

describe("VulnerabilitiesPage threat intel indicators (F02)", () => {
  it("renders 'Explotada activamente' badge only for KEV findings and formats EPSS", async () => {
    const { user, scan } = stubCommon();
    const kevVuln = makeVulnerability({
      id: "00000000-0000-4000-8000-000000000311",
      scan_id: scan.id,
      title: "Log4Shell",
      in_kev: true,
      epss_score: 0.97565,
    });
    const regularVuln = makeVulnerability({
      id: "00000000-0000-4000-8000-000000000312",
      scan_id: scan.id,
      title: "Regular Finding",
      in_kev: false,
      epss_score: null,
    });

    server.use(
      http.get("/api/v1/vulnerabilities/", () =>
        HttpResponse.json({
          ...vulnerabilityList([kevVuln, regularVuln]),
          threat_intel_updated_at: new Date().toISOString(),
        }),
      ),
    );

    renderShell(<VulnerabilitiesPage />, currentUserQueryKey, user);
    expect(await screen.findByText("Log4Shell")).toBeInTheDocument();
    expect(screen.getAllByText("Explotada activamente")).toHaveLength(1);
    expect(screen.getByText(/97[,.]6\s*%/)).toBeInTheDocument();
  });

  it("shows stale notice when threat_intel_updated_at is older than 7 days", async () => {
    const { user, scan } = stubCommon();
    const v = makeVulnerability({ scan_id: scan.id });
    const oldDate = new Date(Date.now() - 10 * 24 * 3600 * 1000).toISOString();

    server.use(
      http.get("/api/v1/vulnerabilities/", () =>
        HttpResponse.json({
          ...vulnerabilityList([v]),
          threat_intel_updated_at: oldDate,
        }),
      ),
    );

    renderShell(<VulnerabilitiesPage />, currentUserQueryKey, user);
    await waitFor(() => {
      expect(screen.getByText(/datos de explotación del/i)).toBeInTheDocument();
    });
  });

  it("shows no-data message when threat_intel_updated_at is null", async () => {
    const { user, scan } = stubCommon();
    const v = makeVulnerability({ scan_id: scan.id });

    server.use(
      http.get("/api/v1/vulnerabilities/", () =>
        HttpResponse.json({
          ...vulnerabilityList([v]),
          threat_intel_updated_at: null,
        }),
      ),
    );

    renderShell(<VulnerabilitiesPage />, currentUserQueryKey, user);
    await waitFor(() => {
      expect(screen.getByText(/sin datos de explotación todavía/i)).toBeInTheDocument();
    });
  });
});
