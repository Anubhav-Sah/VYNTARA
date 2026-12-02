export type OrgRole = "owner" | "admin" | "analyst" | "member" | "viewer";

export interface User {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  created_at: string;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface AuthResponse {
  user: User;
  tokens: TokenPair;
}

export interface OrganizationSummary {
  id: string;
  name: string;
  slug: string;
  created_at: string;
  updated_at: string;
  role: OrgRole;
  permissions: string[];
}

export interface OrganizationMember {
  id: string;
  organization_id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: OrgRole;
  created_at: string;
}
