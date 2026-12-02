import { ApiError, networkError, parseApiError } from "@/api/errors";
import { getActingTenant, getBearer, refreshSession } from "@/api/session";

export interface ApiRequestOptions extends Omit<RequestInit, "body" | "headers"> {
  /** Plain data serialized as JSON. */
  body?: unknown;
  headers?: HeadersInit;
  /** Set false for public endpoints (login, refresh): no bearer and no retry. */
  auth?: boolean;
  /**
   * How to decode a successful body. `json` (default) is used by every
   * endpoint that answers with JSON; `text` covers text exports; `blob`
   * preserves binary payloads such as PDF downloads.
   */
  parseAs?: "json" | "text" | "blob";
}

function buildInit(path: string, options: ApiRequestOptions): RequestInit {
  const { body, auth = true, headers, ...rest } = options;
  const merged = new Headers(headers);
  const init: RequestInit = { ...rest, credentials: "include", headers: merged };
  if (body !== undefined) {
    if (body instanceof FormData) {
      init.body = body;
    } else {
      if (!merged.has("Content-Type")) merged.set("Content-Type", "application/json");
      init.body = JSON.stringify(body);
    }
  }
  if (auth) {
    const current = getBearer();
    if (current !== null) merged.set("Authorization", `Bearer ${current}`);
    const acting = getActingTenant();
    if (
      acting !== null &&
      !path.startsWith("/api/v1/delegations") &&
      !path.startsWith("/api/v1/auth") &&
      !path.startsWith("/api/v1/users") &&
      !path.startsWith("/api/v1/tenants") &&
      !path.startsWith("/api/v1/sharing") &&
      !merged.has("X-Acting-Tenant")
    ) {
      merged.set("X-Acting-Tenant", acting.id);
    }
  }
  return init;
}

async function send(path: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(path, init);
  } catch (cause) {
    throw networkError(cause);
  }
}

async function read<T>(response: Response, parseAs: "json" | "text" | "blob"): Promise<T> {
  if (!response.ok) throw await parseApiError(response);
  if (response.status === 204) return undefined as T;
  if (parseAs === "blob") return (await response.blob()) as T;
  const text = await response.text();
  if (parseAs === "text") return text as T;
  if (text === "") return undefined as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    throw new ApiError(response.status, "No se pudo leer la respuesta del servidor.");
  }
}

/**
 * Request the API with the in-memory bearer. A 401 triggers exactly one
 * single-flight refresh and one retry; anything else is parsed into `ApiError`.
 */
export async function apiFetch<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const { auth = true, parseAs = "json" } = options;
  let response = await send(path, buildInit(path, options));
  if (response.status === 401 && auth) {
    const refreshed = await refreshSession();
    if (refreshed !== null) response = await send(path, buildInit(path, options));
  }
  return read<T>(response, parseAs);
}
