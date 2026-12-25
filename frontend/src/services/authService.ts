import { apiRequest } from './apiClient'
import type {
  AuthTokenResponse,
  CurrentUserResponse,
  LoginPayload,
  RegisterPayload,
  User,
} from '@/types/auth'

export interface AuthSessionItem {
  id: string
  token_family_id: string
  auth_method: string
  user_agent: string | null
  created_at: string
  last_rotated_at: string | null
  expires_at: string
  is_current: boolean
}

export interface SSOProviderLookup {
  sso_available: boolean
  sso_enforced: boolean
  organization_slug: string | null
  organization_name: string | null
  provider_type: string | null
  provider_preset: string | null
  display_name: string | null
}

export interface SSOInitiateResult {
  authorization_url: string
  state: string
  provider_type: string
  pkce_enabled: boolean
}

export const authService = {
  register(payload: RegisterPayload): Promise<AuthTokenResponse> {
    return apiRequest<AuthTokenResponse>('/auth/register', {
      method: 'POST',
      body: payload,
      skipAuth: true,
    })
  },
  login(payload: LoginPayload): Promise<AuthTokenResponse> {
    return apiRequest<AuthTokenResponse>('/auth/login', {
      method: 'POST',
      body: payload,
      skipAuth: true,
    })
  },
  refresh(): Promise<AuthTokenResponse> {
    return apiRequest<AuthTokenResponse>('/auth/refresh', {
      method: 'POST',
      skipAuth: true,
    })
  },
  getCurrentUser(): Promise<CurrentUserResponse> {
    return apiRequest<CurrentUserResponse>('/auth/me')
  },
  updateProfile(fullName: string): Promise<User> {
    return apiRequest<User>('/auth/me', {
      method: 'PATCH',
      body: { full_name: fullName },
    })
  },
  logout(): Promise<{ revoked: boolean }> {
    return apiRequest<{ revoked: boolean }>('/auth/logout', {
      method: 'POST',
    })
  },
  logoutAll(): Promise<{ revoked_sessions: number }> {
    return apiRequest<{ revoked_sessions: number }>('/auth/logout-all', {
      method: 'POST',
    })
  },
  listSessions(): Promise<AuthSessionItem[]> {
    return apiRequest<AuthSessionItem[]>('/auth/sessions')
  },
  revokeSession(sessionId: string): Promise<{ revoked: boolean }> {
    return apiRequest<{ revoked: boolean }>(`/auth/sessions/${sessionId}`, {
      method: 'DELETE',
    })
  },
  lookupSso(email: string): Promise<SSOProviderLookup> {
    return apiRequest<SSOProviderLookup>(
      `/auth/sso/providers?email=${encodeURIComponent(email)}`,
      { skipAuth: true },
    )
  },
  initiateSso(orgSlug: string, redirectAfterLogin = '/'): Promise<SSOInitiateResult> {
    return apiRequest<SSOInitiateResult>(`/auth/sso/${encodeURIComponent(orgSlug)}/initiate`, {
      method: 'POST',
      body: { redirect_after_login: redirectAfterLogin },
      skipAuth: true,
    })
  },
}
