export type HealthResponse = {
  status: "ok";
};

export type UserRole = "admin" | "annotator";

export type AuthenticatedUser = {
  id: string;
  email: string;
  username: string;
  role: UserRole;
  is_active: boolean;
  is_verified: boolean;
  created_at: string;
  updated_at: string;
  last_login_at: string | null;
};

export type AuthResponse = {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: AuthenticatedUser;
};
