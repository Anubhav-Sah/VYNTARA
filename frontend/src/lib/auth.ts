import type { TokenPair } from "@/types/auth";

const ACCESS_TOKEN_KEY = "vyntara_access_token";
const REFRESH_TOKEN_KEY = "vyntara_refresh_token";
const ACTIVE_ORG_KEY = "vyntara_active_org_id";

function isBrowser(): boolean {
  return typeof window !== "undefined";
}

export function getAccessToken(): string | null {
  return isBrowser() ? window.localStorage.getItem(ACCESS_TOKEN_KEY) : null;
}

export function getRefreshToken(): string | null {
  return isBrowser() ? window.localStorage.getItem(REFRESH_TOKEN_KEY) : null;
}

export function saveTokens(tokens: TokenPair): void {
  if (!isBrowser()) return;
  window.localStorage.setItem(ACCESS_TOKEN_KEY, tokens.access_token);
  window.localStorage.setItem(REFRESH_TOKEN_KEY, tokens.refresh_token);
}

export function clearSession(): void {
  if (!isBrowser()) return;
  window.localStorage.removeItem(ACCESS_TOKEN_KEY);
  window.localStorage.removeItem(REFRESH_TOKEN_KEY);
  window.localStorage.removeItem(ACTIVE_ORG_KEY);
}

export function getActiveOrgId(): string | null {
  return isBrowser() ? window.localStorage.getItem(ACTIVE_ORG_KEY) : null;
}

export function setActiveOrgId(orgId: string): void {
  if (!isBrowser()) return;
  window.localStorage.setItem(ACTIVE_ORG_KEY, orgId);
}
