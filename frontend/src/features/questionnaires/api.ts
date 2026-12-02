import { apiFetch } from "@/api/client";
import type {
  ControlDeclarationListOut,
  ControlDeclarationOut,
  ControlDeclareRequest,
  ControlListOut,
  CopilotQuotaOut,
  QuestionnaireDetailOut,
  QuestionnaireItemApproveRequest,
  QuestionnaireItemOut,
  QuestionnaireListOut,
  QuestionnaireOut,
} from "@/api/schema";

export function listControls(q?: string): Promise<ControlListOut> {
  const qs = q ? `?q=${encodeURIComponent(q)}&limit=100` : "?limit=100";
  return apiFetch<ControlListOut>(`/api/v1/controls${qs}`);
}

export function listDeclarations(): Promise<ControlDeclarationListOut> {
  return apiFetch<ControlDeclarationListOut>("/api/v1/controls/declarations?limit=100");
}

export function declareControl(
  controlId: string,
  body: ControlDeclareRequest,
): Promise<ControlDeclarationOut> {
  return apiFetch<ControlDeclarationOut>(`/api/v1/controls/${controlId}/declare`, {
    method: "POST",
    body,
  });
}

export function getCopilotQuota(): Promise<CopilotQuotaOut> {
  return apiFetch<CopilotQuotaOut>("/api/v1/questionnaires/quota");
}

export function listQuestionnaires(): Promise<QuestionnaireListOut> {
  return apiFetch<QuestionnaireListOut>("/api/v1/questionnaires");
}

export function uploadQuestionnaire(formData: FormData): Promise<QuestionnaireOut> {
  return apiFetch<QuestionnaireOut>("/api/v1/questionnaires", {
    method: "POST",
    body: formData,
  });
}

export function processQuestionnaire(id: string): Promise<QuestionnaireOut> {
  return apiFetch<QuestionnaireOut>(`/api/v1/questionnaires/${id}/process`, {
    method: "POST",
  });
}

export function getQuestionnaireDetail(id: string): Promise<QuestionnaireDetailOut> {
  return apiFetch<QuestionnaireDetailOut>(`/api/v1/questionnaires/${id}`);
}

export function approveOrEditItem(
  questionnaireId: string,
  itemId: string,
  body: QuestionnaireItemApproveRequest,
): Promise<QuestionnaireItemOut> {
  return apiFetch<QuestionnaireItemOut>(
    `/api/v1/questionnaires/${questionnaireId}/items/${itemId}`,
    { method: "PATCH", body },
  );
}

export function exportQuestionnaire(id: string): Promise<Blob> {
  return apiFetch<Blob>(`/api/v1/questionnaires/${id}/export`, { parseAs: "blob" });
}

export function deleteQuestionnaire(id: string): Promise<void> {
  return apiFetch<void>(`/api/v1/questionnaires/${id}`, { method: "DELETE" });
}
