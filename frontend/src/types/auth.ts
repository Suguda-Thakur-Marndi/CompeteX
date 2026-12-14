import type { OrganizationSummary } from './organization'

export interface User {
  id: string
  email: string
  full_name: string
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface AuthTokenResponse {
  access_token: string
  token_type: string
  expires_in: number
  user: User
  organizations: OrganizationSummary[]
}

export interface CurrentUserResponse {
  user: User
  organizations: OrganizationSummary[]
}

export interface LoginPayload {
  email: string
  password: string
}

export interface RegisterPayload {
  email: string
  full_name: string
  password: string
  organization_name?: string
}
