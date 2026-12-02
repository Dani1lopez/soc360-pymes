import { createFileRoute } from "@tanstack/react-router";
import { QuestionnairesPage } from "@/features/questionnaires";

export const Route = createFileRoute("/app/_authenticated/cuestionarios")({
  component: QuestionnairesPage,
});
