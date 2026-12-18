import { apiRequest } from './apiClient'
import type {
  AuthTokenResponse,
  CurrentUserResponse,
  LoginPayload,
  RegisterPayload,
  User,
} from '@/types/auth'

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
}
