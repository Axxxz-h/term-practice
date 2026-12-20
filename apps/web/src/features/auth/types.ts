export interface AuthUser {
  id: string;
  email: string;
}

export interface AuthStatus {
  authenticated: boolean;
  user: AuthUser | null;
  needs_legacy_claim: boolean;
  can_claim_legacy?: boolean;
}