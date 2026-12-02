import { fireEvent, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { currentUserQueryKey } from "@/features/auth";
import { makeUser } from "@/test/fixtures/auth";
import { renderShell } from "@/test/render";
import { QuestionnairesPage } from "./questionnaires-page";

afterEach(() => {
  vi.restoreAllMocks();
});

test("renders questionnaires, quota, and approves an item", async () => {
  const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = typeof input === "string" ? input : input.toString();
    if (url.includes("/api/v1/questionnaires/quota")) {
      return new Response(
        JSON.stringify({ daily_limit: 100, used_today: 2, remaining_today: 98, llm_enabled: true }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    if (url.includes("/api/v1/questionnaires/q1/items/i1") && init?.method === "PATCH") {
      return new Response(
        JSON.stringify({
          id: "i1",
          questionnaire_id: "q1",
          row_index: 1,
          question_text: "¿Usan MFA?",
          control_ids: ["ctrl-mfa-access"],
          answer_draft: "MFA declarado.",
          evidence_ids: [],
          confidence: "manual",
          approval_status: "approved",
          approved_answer: "MFA declarado.",
          approved_at: "2026-12-02T10:00:00Z",
          warnings: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    if (url.includes("/api/v1/questionnaires/q1")) {
      return new Response(
        JSON.stringify({
          questionnaire: {
            id: "q1",
            tenant_id: "11111111-1111-1111-1111-111111111111",
            name: "Cliente ACME",
            source_format: "csv",
            question_column: "Pregunta",
            status: "ready",
            total_questions: 1,
            processed_questions: 1,
            llm_calls_used: 0,
            retention_expires_at: "2027-03-01T00:00:00Z",
            created_at: "2026-12-02T09:00:00Z",
          },
          items: [
            {
              id: "i1",
              questionnaire_id: "q1",
              row_index: 1,
              question_text: "¿Usan MFA?",
              control_ids: ["ctrl-mfa-access"],
              answer_draft: "MFA declarado.",
              evidence_ids: [],
              confidence: "manual",
              approval_status: "draft",
              approved_answer: null,
              approved_at: null,
              warnings: [],
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    if (url.includes("/api/v1/questionnaires")) {
      return new Response(
        JSON.stringify({
          items: [
            {
              id: "q1",
              tenant_id: "11111111-1111-1111-1111-111111111111",
              name: "Cliente ACME",
              source_format: "csv",
              question_column: "Pregunta",
              status: "ready",
              total_questions: 1,
              processed_questions: 1,
              llm_calls_used: 0,
              retention_expires_at: "2027-03-01T00:00:00Z",
              created_at: "2026-12-02T09:00:00Z",
            },
          ],
          total: 1,
          limit: 50,
          offset: 0,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    if (url.includes("/api/v1/controls/declarations")) {
      return new Response(JSON.stringify({ items: [], total: 0, limit: 100, offset: 0 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.includes("/api/v1/controls")) {
      return new Response(
        JSON.stringify({
          items: [
            {
              id: "ctrl-mfa-access",
              title_es: "Autenticación multifactor (MFA)",
              description_es: "MFA",
              mappings: { nis2: ["21.2.j"] },
              evidence_kinds: [],
              declarable: true,
              keywords: ["mfa"],
            },
          ],
          total: 1,
          limit: 100,
          offset: 0,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    return new Response("{}", { status: 404 });
  });

  renderShell(<QuestionnairesPage />, currentUserQueryKey, makeUser({ role: "admin" }));

  expect(await screen.findByText("Cliente ACME")).toBeInTheDocument();
  expect(await screen.findByText("2 / 100 llamadas hoy")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Ver preguntas" }));
  expect(await screen.findByText("1. ¿Usan MFA?")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Aprobar" }));
  expect(fetchMock).toHaveBeenCalled();
});
