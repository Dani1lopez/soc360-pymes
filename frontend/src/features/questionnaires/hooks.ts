import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ControlDeclareRequest, QuestionnaireItemApproveRequest } from "@/api/schema";
import {
  approveOrEditItem,
  declareControl,
  deleteQuestionnaire,
  getCopilotQuota,
  getQuestionnaireDetail,
  listControls,
  listDeclarations,
  listQuestionnaires,
  processQuestionnaire,
  uploadQuestionnaire,
} from "./api";

export const CONTROLS_KEY = ["controls", "catalog"] as const;
export const DECLARATIONS_KEY = ["controls", "declarations"] as const;
export const QUESTIONNAIRES_KEY = ["questionnaires", "list"] as const;
export const QUOTA_KEY = ["questionnaires", "quota"] as const;

export function useControls(q?: string) {
  return useQuery({
    queryKey: [...CONTROLS_KEY, q ?? ""],
    queryFn: () => listControls(q),
  });
}

export function useDeclarations() {
  return useQuery({
    queryKey: DECLARATIONS_KEY,
    queryFn: () => listDeclarations(),
  });
}

export function useDeclareControl() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ controlId, body }: { controlId: string; body: ControlDeclareRequest }) =>
      declareControl(controlId, body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: DECLARATIONS_KEY });
    },
  });
}

export function useCopilotQuota() {
  return useQuery({
    queryKey: QUOTA_KEY,
    queryFn: () => getCopilotQuota(),
  });
}

export function useQuestionnaires() {
  return useQuery({
    queryKey: QUESTIONNAIRES_KEY,
    queryFn: () => listQuestionnaires(),
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      return items.some((q) => q.status === "processing") ? 3000 : false;
    },
  });
}

export function useQuestionnaireDetail(id: string | null) {
  return useQuery({
    queryKey: ["questionnaires", "detail", id],
    queryFn: () => getQuestionnaireDetail(id!),
    enabled: Boolean(id),
    refetchInterval: (query) =>
      query.state.data?.questionnaire.status === "processing" ? 3000 : false,
  });
}

export function useUploadQuestionnaire() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (formData: FormData) => uploadQuestionnaire(formData),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: QUESTIONNAIRES_KEY });
    },
  });
}

export function useProcessQuestionnaire() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => processQuestionnaire(id),
    onSuccess: (_data, id) => {
      void qc.invalidateQueries({ queryKey: QUESTIONNAIRES_KEY });
      void qc.invalidateQueries({ queryKey: ["questionnaires", "detail", id] });
      void qc.invalidateQueries({ queryKey: QUOTA_KEY });
    },
  });
}

export function useApproveOrEditItem(questionnaireId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ itemId, body }: { itemId: string; body: QuestionnaireItemApproveRequest }) =>
      approveOrEditItem(questionnaireId, itemId, body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["questionnaires", "detail", questionnaireId] });
    },
  });
}

export function useDeleteQuestionnaire() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => deleteQuestionnaire(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: QUESTIONNAIRES_KEY });
    },
  });
}
