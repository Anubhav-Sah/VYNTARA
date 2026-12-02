import {
  clearSession,
  getAccessToken,
  getRefreshToken,
  saveTokens,
} from "@/lib/auth";
import type { TokenPair } from "@/types/auth";

const DEFAULT_API_BASE_URL = "http://localhost:8000/api/v1";

export function getApiBaseUrl(): string {
  return process.env.NEXT_PUBLIC_API_URL ?? DEFAULT_API_BASE_URL;
}

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = "api_error") {
    super(message);
    this.status = status;
    this.code = code;
  }
}

interface ApiFetchOptions extends RequestInit {
  auth?: boolean;
  retryOnUnauthorized?: boolean;
}

async function tryRefreshSession(): Promise<boolean> {
  const refreshToken = getRefreshToken();
  if (!refreshToken) return false;

  const response = await fetch(`${getApiBaseUrl()}/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshToken }),
    cache: "no-store",
  });

  if (!response.ok) {
    clearSession();
    return false;
  }

  const tokens = (await response.json()) as TokenPair;
  saveTokens(tokens);
  return true;
}

export async function apiFetch<T>(
  path: string,
  options: ApiFetchOptions = {}
): Promise<T> {
  const { auth = false, retryOnUnauthorized = true, ...init } = options;
  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (auth) {
    const token = getAccessToken();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  }

  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}${path}`, {
      ...init,
      headers,
      cache: "no-store",
    });
  } catch {
    throw new ApiError(
      `Cannot reach backend API at ${getApiBaseUrl()}. Make sure the FastAPI server is running on port 8000.`,
      0,
      "network_error"
    );
  }

  if (response.status === 401 && auth && retryOnUnauthorized) {
    const refreshed = await tryRefreshSession();
    if (refreshed) {
      return apiFetch<T>(path, {
        ...options,
        retryOnUnauthorized: false,
      });
    }
  }

  if (!response.ok) {
    let message = `API request failed (${response.status})`;
    let code = "api_error";
    try {
      const body = (await response.json()) as {
        error?: { code?: string; message?: string };
        detail?: string;
      };
      if (body.error?.message) {
        message = body.error.message;
        code = body.error.code ?? code;
      } else if (body.detail) {
        message = body.detail;
      }
    } catch {
      // Fall back to HTTP status text.
    }
    throw new ApiError(message, response.status, code);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}
