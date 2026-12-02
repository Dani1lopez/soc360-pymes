import { useState } from "react";
import { CheckCircle2, Download, FileSpreadsheet, ShieldCheck, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { SectionCard } from "@/components/section-card";
import { ADMIN_ROLES, hasAnyRole, useCurrentUser } from "@/features/auth";
import { exportQuestionnaire } from "../api";
import {
  useApproveOrEditItem,
  useControls,
  useCopilotQuota,
  useDeclarations,
  useDeclareControl,
  useDeleteQuestionnaire,
  useProcessQuestionnaire,
  useQuestionnaireDetail,
  useQuestionnaires,
  useUploadQuestionnaire,
} from "../hooks";

export function QuestionnairesPage() {
  const { data: user } = useCurrentUser();
  const isAdmin = Boolean(user && hasAnyRole(user, ADMIN_ROLES));

  const quotaQuery = useCopilotQuota();
  const questionnairesQuery = useQuestionnaires();
  const controlsQuery = useControls();
  const declarationsQuery = useDeclarations();

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const detailQuery = useQuestionnaireDetail(selectedId);

  const uploadMutation = useUploadQuestionnaire();
  const processMutation = useProcessQuestionnaire();
  const deleteMutation = useDeleteQuestionnaire();
  const declareMutation = useDeclareControl();
  const itemMutation = useApproveOrEditItem(selectedId ?? "");

  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [questionColumn, setQuestionColumn] = useState("");
  const [exportError, setExportError] = useState<string | null>(null);
  const [editingItemId, setEditingItemId] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [declareControlId, setDeclareControlId] = useState("ctrl-mfa-access");
  const [declareStatement, setDeclareStatement] = useState("");

  const questionnaires = questionnairesQuery.data?.items ?? [];
  const controls = controlsQuery.data?.items ?? [];
  const declarations = declarationsQuery.data?.items ?? [];
  const quota = quotaQuery.data;

  const handleUpload = (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("name", name.trim() || file.name);
    if (questionColumn.trim()) {
      fd.append("question_column", questionColumn.trim());
    }
    uploadMutation.mutate(fd, {
      onSuccess: (created) => {
        setSelectedId(created.id);
        setFile(null);
        setName("");
        setQuestionColumn("");
      },
    });
  };

  const handleExport = async (id: string, qName: string) => {
    setExportError(null);
    try {
      const blob = await exportQuestionnaire(id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${qName.replace(/[^a-zA-Z0-9_-]/g, "_")}_respondido.xlsx`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setExportError(err instanceof Error ? err.message : "No se pudo exportar el cuestionario.");
    }
  };

  const handleDeclare = (e: React.FormEvent) => {
    e.preventDefault();
    if (declareStatement.trim().length < 10) return;
    declareMutation.mutate(
      {
        controlId: declareControlId,
        body: { statement: declareStatement.trim(), valid_days: 365 },
      },
      { onSuccess: () => setDeclareStatement("") },
    );
  };

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Cuestionarios y controles</h1>
          <p className="text-sm text-muted-foreground">
            Responde cuestionarios de seguridad de clientes citando evidencias verificadas o
            autodeclaraciones.
          </p>
        </div>
        {quota && (
          <div className="rounded-md border border-border bg-card px-3 py-1.5 text-xs">
            <span className="font-medium">Copiloto IA: </span>
            {quota.llm_enabled
              ? `${quota.used_today} / ${quota.daily_limit} llamadas hoy`
              : "Modo manual (IA desactivada)"}
          </div>
        )}
      </header>

      {isAdmin && (
        <SectionCard
          title="Subir cuestionario"
          description="Formatos .xlsx o .csv hasta 2 MB y 500 preguntas (retención 90 días)."
          icon={<Upload className="size-4" />}
        >
          <form onSubmit={handleUpload} className="flex flex-wrap items-end gap-3">
            <div>
              <label htmlFor="q-name" className="block text-xs font-medium">
                Nombre
              </label>
              <input
                id="q-name"
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Ej. Cuestionario Cliente ACME"
                className="mt-1 rounded-md border border-border bg-background px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="q-col" className="block text-xs font-medium">
                Columna de preguntas (opcional)
              </label>
              <input
                id="q-col"
                type="text"
                value={questionColumn}
                onChange={(e) => setQuestionColumn(e.target.value)}
                placeholder="Auto-detectar"
                className="mt-1 rounded-md border border-border bg-background px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="q-file" className="block text-xs font-medium">
                Archivo (.xlsx / .csv)
              </label>
              <input
                id="q-file"
                type="file"
                accept=".xlsx,.csv"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="mt-1 text-sm"
              />
            </div>
            <Button type="submit" disabled={!file || uploadMutation.isPending}>
              {uploadMutation.isPending ? "Subiendo..." : "Subir"}
            </Button>
          </form>
          {uploadMutation.isError && (
            <p
              role="alert"
              className="mt-2 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive"
            >
              {uploadMutation.error?.message ?? "No se pudo subir el cuestionario."}
            </p>
          )}
        </SectionCard>
      )}

      {(processMutation.isError ||
        deleteMutation.isError ||
        itemMutation.isError ||
        declareMutation.isError ||
        exportError) && (
        <p
          role="alert"
          className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive"
        >
          {exportError ??
            processMutation.error?.message ??
            deleteMutation.error?.message ??
            itemMutation.error?.message ??
            declareMutation.error?.message ??
            "No se pudo completar la operación."}
        </p>
      )}

      <SectionCard
        title="Cuestionarios"
        description="Selecciona un cuestionario para revisar y aprobar sus respuestas."
        icon={<FileSpreadsheet className="size-4" />}
      >
        {questionnaires.length === 0 ? (
          <p className="text-sm text-muted-foreground">No hay cuestionarios subidos todavía.</p>
        ) : (
          <div className="space-y-2">
            {questionnaires.map((q) => (
              <div
                key={q.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border/70 px-3 py-2 text-sm"
              >
                <div>
                  <span className="font-medium">{q.name}</span>
                  <span className="ml-2 text-xs text-muted-foreground">
                    {q.processed_questions}/{q.total_questions} · {q.status}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <Button size="sm" variant="outline" onClick={() => setSelectedId(q.id)}>
                    Ver preguntas
                  </Button>
                  {isAdmin && (
                    <>
                      <Button
                        size="sm"
                        disabled={processMutation.isPending}
                        onClick={() => processMutation.mutate(q.id)}
                      >
                        Proponer respuestas
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => void handleExport(q.id, q.name)}
                      >
                        <Download aria-hidden="true" className="mr-1 size-3.5" />
                        Exportar XLSX
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => deleteMutation.mutate(q.id)}>
                        Borrar
                      </Button>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </SectionCard>

      {detailQuery.data && (
        <SectionCard
          title={`Preguntas: ${detailQuery.data.questionnaire.name}`}
          description="Solo se exportan las respuestas aprobadas o editadas manualmente."
          icon={<CheckCircle2 className="size-4" />}
        >
          <div className="space-y-3">
            {detailQuery.data.items.map((item) => (
              <div key={item.id} className="space-y-2 rounded-md border border-border p-3 text-sm">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <p className="font-medium">
                    {item.row_index}. {item.question_text}
                  </p>
                  <span className="rounded bg-muted px-2 py-0.5 text-xs">
                    {item.approval_status} · {item.confidence}
                  </span>
                </div>
                <p className="text-muted-foreground">
                  {item.approved_answer ?? (item.answer_draft || "Pendiente de procesar")}
                </p>
                {item.evidence_ids.length > 0 && (
                  <p className="text-xs text-muted-foreground">
                    Evidencias: {item.evidence_ids.join(", ")}
                  </p>
                )}
                {item.warnings.length > 0 && (
                  <p className="text-xs text-amber-600">{item.warnings.join(" · ")}</p>
                )}
                {isAdmin && (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <Button
                      size="sm"
                      onClick={() =>
                        itemMutation.mutate({ itemId: item.id, body: { action: "approve" } })
                      }
                    >
                      Aprobar
                    </Button>
                    {editingItemId === item.id ? (
                      <div className="flex w-full items-center gap-2 pt-1">
                        <input
                          type="text"
                          value={editText}
                          onChange={(e) => setEditText(e.target.value)}
                          placeholder="Respuesta editada..."
                          className="flex-1 rounded-md border border-border bg-background px-2 py-1 text-sm"
                        />
                        <Button
                          size="sm"
                          onClick={() =>
                            itemMutation.mutate(
                              {
                                itemId: item.id,
                                body: { action: "edit", approved_answer: editText },
                              },
                              { onSuccess: () => setEditingItemId(null) },
                            )
                          }
                        >
                          Guardar
                        </Button>
                      </div>
                    ) : (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => {
                          setEditingItemId(item.id);
                          setEditText(item.approved_answer ?? item.answer_draft);
                        }}
                      >
                        Editar
                      </Button>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        </SectionCard>
      )}

      <SectionCard
        title="Autodeclaraciones de controles"
        description="Para controles organizativos que no se verifican por escaneo. Se muestran siempre como «Declarado», nunca como «Verificado»."
        icon={<ShieldCheck className="size-4" />}
      >
        {isAdmin && (
          <form onSubmit={handleDeclare} className="mb-4 flex flex-wrap items-end gap-3">
            <div>
              <label htmlFor="ctrl-select" className="block text-xs font-medium">
                Control
              </label>
              <select
                id="ctrl-select"
                value={declareControlId}
                onChange={(e) => setDeclareControlId(e.target.value)}
                className="mt-1 rounded-md border border-border bg-background px-2 py-1.5 text-sm"
              >
                {controls
                  .filter((c) => c.declarable)
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.title_es}
                    </option>
                  ))}
              </select>
            </div>
            <div className="flex-1">
              <label htmlFor="ctrl-stmt" className="block text-xs font-medium">
                Declaración
              </label>
              <input
                id="ctrl-stmt"
                type="text"
                value={declareStatement}
                onChange={(e) => setDeclareStatement(e.target.value)}
                placeholder="Ej. Usamos MFA obligatorio en el correo corporativo."
                className="mt-1 w-full rounded-md border border-border bg-background px-3 py-1.5 text-sm"
              />
            </div>
            <Button
              type="submit"
              disabled={declareMutation.isPending || declareStatement.trim().length < 10}
            >
              Declarar control
            </Button>
          </form>
        )}
        {declarations.length > 0 && (
          <div className="space-y-1.5 text-xs">
            {declarations.map((d) => (
              <div
                key={d.id}
                className="flex items-center justify-between rounded border border-border/60 px-3 py-1.5"
              >
                <span>
                  <strong>{d.control_id}</strong>: {d.statement}
                </span>
                <span className="rounded bg-amber-500/15 px-2 py-0.5 font-medium text-amber-700 dark:text-amber-300">
                  {d.badge_label}
                </span>
              </div>
            ))}
          </div>
        )}
      </SectionCard>
    </div>
  );
}
