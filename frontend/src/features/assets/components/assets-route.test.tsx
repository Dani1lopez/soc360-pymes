import { useState } from "react";
import { screen, waitFor, within } from "@testing-library/react";
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import { http, HttpResponse } from "msw";
import { fireEvent } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { setActiveTenantId } from "@/lib/active-tenant";
import { makeUser } from "@/test/fixtures/auth";
import { assetList, makeAsset } from "@/test/fixtures/assets";
import { server } from "@/test/msw";
import { renderWithQueryClient } from "@/test/render";
import { AssetsPage } from "./assets-page";

beforeEach(() => setActiveTenantId(null));

/** Simula la ruta: cerrar el panel limpia el activo elegido, como hace la URL. */
function FocusHarness({ initial, onClosed }: { initial?: string; onClosed: () => void }) {
  const [focusAssetId, setFocusAssetId] = useState(initial);
  return (
    <AssetsPage
      focusAssetId={focusAssetId}
      onFocusClosed={() => {
        onClosed();
        setFocusAssetId(undefined);
      }}
    />
  );
}

function renderAt(path: string, focusAssetId?: string, onFocusClosed = () => {}) {
  const root = createRootRoute();
  const assets = createRoute({
    getParentRoute: () => root,
    path: "/app/assets",
    component: () => <FocusHarness initial={focusAssetId} onClosed={onFocusClosed} />,
  });
  const router = createRouter({
    routeTree: root.addChildren([assets]),
    history: createMemoryHistory({ initialEntries: [path] }),
  });
  return renderWithQueryClient(<RouterProvider router={router} />);
}

test("opens the asset sheet for the asset chosen in the search", async () => {
  const target = makeAsset({ id: "a-77", value: "buscado.example" });
  server.use(
    http.get("*/api/v1/users/me", () => HttpResponse.json(makeUser({ role: "viewer" }))),
    http.get("*/api/v1/assets/", () => HttpResponse.json(assetList([makeAsset()]))),
    http.get("*/api/v1/assets/a-77", () => HttpResponse.json(target)),
  );

  const onFocusClosed = vi.fn();
  renderAt("/app/assets", "a-77", onFocusClosed);

  const sheet = await screen.findByRole("dialog");
  await waitFor(() =>
    expect(within(sheet).getAllByText("buscado.example").length).toBeGreaterThan(0),
  );
  fireEvent.keyDown(sheet, { key: "Escape" });
  expect(onFocusClosed).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("opens no sheet without a chosen asset", async () => {
  server.use(
    http.get("*/api/v1/users/me", () => HttpResponse.json(makeUser({ role: "viewer" }))),
    http.get("*/api/v1/assets/", () => HttpResponse.json(assetList([makeAsset()]))),
  );

  renderAt("/app/assets");

  expect(await screen.findByText("acme-corp.example")).toBeInTheDocument();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});
