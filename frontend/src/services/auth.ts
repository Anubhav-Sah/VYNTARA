import { apiFetch } from "@/lib/api";
import { clearSession, getRefreshToken, saveTokens } from "@/lib/auth";
import type { AuthResponse, User } from "@/types/auth";

export async function registerUser(input: {
  email: string;
  full_name: string;
  password: string;
}): Promise<AuthResponse> {
  const data = await apiFetch<AuthResponse>("/auth/register", {
    method: "POST",
    body: JSON.stringify(input),
  });
  saveTokens(data.tokens);
  return data;
}

export async function loginUser(input: {
  email: string;
  password: string;
}): Promise<AuthResponse> {
  const data = await apiFetch<AuthResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify(input),
  });
  saveTokens(data.tokens);
  return data;
}

export async function logoutUser(): Promise<void> {
  const refreshToken = getRefreshToken();
  try {
    if (refreshToken) {
      await apiFetch<void>("/auth/logout", {
        method: "POST",
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
    }
  } finally {
    clearSession();
  }
}

export async function fetchCurrentUser(): Promise<User> {
  return apiFetch<User>("/users/me", { auth: true });
}
