import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { authStorage, setUnauthorizedHandler } from '@/services/apiClient'
import { authService } from '@/services/authService'
import type { LoginPayload, RegisterPayload, User } from '@/types/auth'
import type { OrganizationSummary } from '@/types/organization'
import { AuthContext, type AuthContextValue } from './authContext'

function resolveOrganizationId(
  orgs: OrganizationSummary[],
  preferredId: string | null,
): string | null {
  if (orgs.length === 0) {
    return null
  }
  if (preferredId && orgs.some((org) => org.id === preferredId)) {
    return preferredId
  }
  return orgs[0].id
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [user, setUser] = useState<User | null>(null)
  const [organizations, setOrganizations] = useState<OrganizationSummary[]>([])
  const [activeOrganizationId, setActiveOrgState] = useState<string | null>(() =>
    authStorage.getActiveOrganizationId(),
  )
  const [isLoading, setIsLoading] = useState<boolean>(true)
  const [sessionExpiredReason, setSessionExpiredReason] = useState<string | null>(null)
  const hadAuthenticatedRef = useRef(false)

  const clearSessionState = useCallback(() => {
    authStorage.clearToken()
    authStorage.clearActiveOrganizationId()
    setUser(null)
    setOrganizations([])
    setActiveOrgState(null)
    queryClient.clear()
  }, [queryClient])

  const handleSessionExpired = useCallback(() => {
    const showExpiredBanner = hadAuthenticatedRef.current
    hadAuthenticatedRef.current = false
    clearSessionState()
    if (showExpiredBanner) {
      setSessionExpiredReason('Your session has expired. Please sign in again to continue.')
    }
  }, [clearSessionState])

  const clearSession = useCallback(() => {
    hadAuthenticatedRef.current = false
    void authService.logout().catch(() => {
      // Ignore network errors while clearing local session state
    })
    setSessionExpiredReason(null)
    clearSessionState()
  }, [clearSessionState])

  const logoutAll = useCallback(async () => {
    hadAuthenticatedRef.current = false
    try {
      await authService.logoutAll()
    } catch {
      // Always clear local UI state even if request fails
    }
    setSessionExpiredReason(null)
    clearSessionState()
  }, [clearSessionState])

  const clearSessionExpiredReason = useCallback(() => {
    setSessionExpiredReason(null)
  }, [])

  const applyAuthenticatedState = useCallback(
    (nextUser: User, nextOrgs: OrganizationSummary[]) => {
      // Actively clear any legacy localStorage JWT tokens during migration to HttpOnly cookies
      authStorage.clearToken()
      hadAuthenticatedRef.current = true
      setSessionExpiredReason(null)
      setUser(nextUser)
      setOrganizations(nextOrgs)
      const resolvedId = resolveOrganizationId(nextOrgs, authStorage.getActiveOrganizationId())
      setActiveOrgState(resolvedId)
      if (resolvedId) {
        authStorage.setActiveOrganizationId(resolvedId)
      } else {
        authStorage.clearActiveOrganizationId()
      }
    },
    [],
  )

  const refreshSession = useCallback(async () => {
    try {
      const response = await authService.getCurrentUser()
      applyAuthenticatedState(response.user, response.organizations)
    } catch {
      handleSessionExpired()
    } finally {
      setIsLoading(false)
    }
  }, [applyAuthenticatedState, handleSessionExpired])

  useEffect(() => {
    setUnauthorizedHandler(handleSessionExpired)
    return () => setUnauthorizedHandler(null)
  }, [handleSessionExpired])

  useEffect(() => {
    let cancelled = false
    authStorage.clearToken()
    authService
      .getCurrentUser()
      .then((response) => {
        if (!cancelled) {
          applyAuthenticatedState(response.user, response.organizations)
        }
      })
      .catch(() => {
        if (!cancelled) {
          clearSessionState()
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoading(false)
        }
      })
    return () => {
      cancelled = true
    }
  }, [applyAuthenticatedState, clearSessionState])

  const login = useCallback(
    async (payload: LoginPayload) => {
      const response = await authService.login(payload)
      applyAuthenticatedState(response.user, response.organizations)
    },
    [applyAuthenticatedState],
  )

  const register = useCallback(
    async (payload: RegisterPayload) => {
      const response = await authService.register(payload)
      applyAuthenticatedState(response.user, response.organizations)
    },
    [applyAuthenticatedState],
  )

  const setActiveOrganizationId = useCallback(
    (organizationId: string) => {
      if (organizationId !== activeOrganizationId) {
        // Prevent cross-organization React Query cache bleed across detail views
        queryClient.clear()
      }
      setActiveOrgState(organizationId)
      authStorage.setActiveOrganizationId(organizationId)
    },
    [activeOrganizationId, queryClient],
  )

  const activeOrganization = useMemo(
    () => organizations.find((org) => org.id === activeOrganizationId) ?? null,
    [organizations, activeOrganizationId],
  )

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      organizations,
      activeOrganization,
      activeOrganizationId,
      isAuthenticated: Boolean(user),
      isLoading,
      sessionExpiredReason,
      clearSessionExpiredReason,
      setActiveOrganizationId,
      login,
      register,
      logout: clearSession,
      logoutAll,
      refreshSession,
    }),
    [
      user,
      organizations,
      activeOrganization,
      activeOrganizationId,
      isLoading,
      sessionExpiredReason,
      clearSessionExpiredReason,
      setActiveOrganizationId,
      login,
      register,
      clearSession,
      logoutAll,
      refreshSession,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
