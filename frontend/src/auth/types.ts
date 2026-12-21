export interface User {
  id: string;
  email: string;
  role: string;
}

export interface TokenResponse {
  token: string;
  refresh_token: string;
  user: User | null;
}