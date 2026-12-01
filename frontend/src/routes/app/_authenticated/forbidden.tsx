import { createFileRoute } from "@tanstack/react-router";
import { ForbiddenPage } from "@/features/auth";

export const Route = createFileRoute("/app/_authenticated/forbidden")({ component: ForbiddenPage });
