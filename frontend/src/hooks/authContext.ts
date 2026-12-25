import { createContext } from 'react'
import type { LoginPayload, RegisterPayload, User } from '@/types/auth'
import type { OrganizationSummary } from '@/types/organization'

export interface AuthContextValue {
  user: User | null
  organizations: OrganizationSummary[]
  activeOrganization: OrganizationSummary | null
  activeOrganizationId: string | null
  isAuthenticated: boolean
  isLoading: boolean
  sessionExpiredReason?: string | null
  clearSessionExpiredReason?: () => void
  setActiveOrganizationId: (organizationId: string) => void
  login: (payload: LoginPayload) => Promise<void>
  register: (payload: RegisterPayload) => Promise<void>
  logout: () => void
  logoutAll?: () => Promise<void>
  refreshSession: () => Promise<void>
}

export const AuthContext = createContext<AuthContextValue | undefined>(undefined)
