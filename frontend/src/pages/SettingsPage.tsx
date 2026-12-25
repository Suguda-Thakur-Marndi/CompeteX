import { useState } from 'react'
import type { FormEvent } from 'react'
import { Building2, Plus, RefreshCw, Server, Shield, User as UserIcon } from 'lucide-react'
import { PageHeader } from '@/components/PageHeader'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { HealthBadge } from '@/components/StatusBadge'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAuth } from '@/hooks/useAuth'
import {
  ActiveSessionsPanel,
  EnterpriseSsoPanel,
  GovernancePolicyAuditPanel,
} from '@/modules/enterprise/EnterpriseSettingsTabs'
import { useProxyHealth } from '@/hooks/useCollections'
import { useApiHealth, useDatabaseHealth, useRedisHealth } from '@/hooks/useHealth'
import {
  useAddOrganizationMember,
  useCreateOrganization,
  useOrganizationMembers,
  useUpdateProfile,
} from '@/hooks/useOrganizations'
import { formatTimestamp } from '@/lib/utils'
import { collectionService } from '@/services/collectionService'
import type { ProxyHealthStatus } from '@/types/collection'
import type { OrganizationRole } from '@/types/organization'

export function SettingsPage() {
  const { user, activeOrganization } = useAuth()
  const membersQuery = useOrganizationMembers(activeOrganization?.id ?? null)
  const updateProfile = useUpdateProfile()
  const createOrg = useCreateOrganization()
  const addMember = useAddOrganizationMember(activeOrganization?.id ?? null)

  const apiHealth = useApiHealth()
  const dbHealth = useDatabaseHealth()
  const redisHealth = useRedisHealth()
  const proxyHealthQuery = useProxyHealth(false)
  const [liveProxyResult, setLiveProxyResult] = useState<ProxyHealthStatus | null>(null)
  const [probingProxy, setProbingProxy] = useState(false)

  const [draftFullName, setDraftFullName] = useState<string | null>(null)
  const fullName = draftFullName ?? user?.full_name ?? ''
  const [profileNotice, setProfileNotice] = useState<string | null>(null)
  const [profileError, setProfileError] = useState<string | null>(null)

  const [newOrgName, setNewOrgName] = useState('')
  const [orgError, setOrgError] = useState<string | null>(null)

  const [memberEmail, setMemberEmail] = useState('')
  const [memberRole, setMemberRole] = useState<Exclude<OrganizationRole, 'owner'>>('member')
  const [memberError, setMemberError] = useState<string | null>(null)

  const canManageOrg =
    activeOrganization?.role === 'owner' || activeOrganization?.role === 'admin'

  const handleProfileSave = async (event: FormEvent) => {
    event.preventDefault()
    setProfileNotice(null)
    setProfileError(null)
    try {
      await updateProfile.mutateAsync(fullName)
      setDraftFullName(null)
      setProfileNotice('Profile updated.')
    } catch (err) {
      setProfileError(err instanceof Error ? err.message : 'Unable to update profile')
    }
  }

  const handleCreateOrg = async (event: FormEvent) => {
    event.preventDefault()
    setOrgError(null)
    try {
      await createOrg.mutateAsync(newOrgName)
      setNewOrgName('')
    } catch (err) {
      setOrgError(err instanceof Error ? err.message : 'Unable to create organization')
    }
  }

  const handleAddMember = async (event: FormEvent) => {
    event.preventDefault()
    setMemberError(null)
    try {
      await addMember.mutateAsync({ email: memberEmail, role: memberRole })
      setMemberEmail('')
    } catch (err) {
      setMemberError(err instanceof Error ? err.message : 'Unable to add member')
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Administration"
        title="Settings"
        description="Manage your account profile, multi-tenant organization memberships, and core system diagnostics."
      />

      <Tabs defaultValue="profile" className="space-y-5">
        <TabsList>
          <TabsTrigger value="profile">Account Profile</TabsTrigger>
          <TabsTrigger value="organization">Organization & Team</TabsTrigger>
          <TabsTrigger value="diagnostics">System Diagnostics</TabsTrigger>
          <TabsTrigger value="sessions">Sessions</TabsTrigger>
          <TabsTrigger value="sso">Enterprise SSO</TabsTrigger>
          <TabsTrigger value="governance">Governance & Audit</TabsTrigger>
        </TabsList>

        <TabsContent value="profile">
          <Card className="max-w-xl">
            <CardHeader>
              <div className="flex items-center gap-2">
                <UserIcon className="h-4 w-4 text-blue-400" aria-hidden="true" />
                <CardTitle>User Identity</CardTitle>
              </div>
              <CardDescription>
                Account details authenticated against FastAPI and Argon2/JWT credentials
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleProfileSave} className="space-y-4">
                {profileError && <ErrorBanner title="Profile error" message={profileError} />}
                {profileNotice && (
                  <p className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
                    {profileNotice}
                  </p>
                )}
                <div className="space-y-1.5">
                  <Label htmlFor="settings-email">Email Address</Label>
                  <Input id="settings-email" value={user?.email ?? ''} disabled />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="settings-name">Full Name</Label>
                  <Input
                    id="settings-name"
                    required
                    minLength={2}
                    value={fullName}
                    onChange={(e) => setDraftFullName(e.target.value)}
                  />
                </div>
                <Button type="submit" disabled={updateProfile.isPending}>
                  {updateProfile.isPending ? 'Saving...' : 'Save Changes'}
                </Button>
              </form>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="organization" className="space-y-6">
          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <div className="flex items-center gap-2">
                  <Building2 className="h-4 w-4 text-blue-400" aria-hidden="true" />
                  <CardTitle>Create New Organization</CardTitle>
                </div>
                <CardDescription>
                  Provision an isolated workspace for separate brands or client teams
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleCreateOrg} className="space-y-4">
                  {orgError && <ErrorBanner title="Organization error" message={orgError} />}
                  <div className="space-y-1.5">
                    <Label htmlFor="new-org-name">Organization Name</Label>
                    <Input
                      id="new-org-name"
                      required
                      minLength={2}
                      value={newOrgName}
                      onChange={(e) => setNewOrgName(e.target.value)}
                      placeholder="e.g., EMEA Retail Intelligence"
                    />
                  </div>
                  <Button type="submit" disabled={createOrg.isPending}>
                    <Plus className="h-4 w-4" aria-hidden="true" />
                    {createOrg.isPending ? 'Creating...' : 'Create Organization'}
                  </Button>
                </form>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Add Organization Member</CardTitle>
                <CardDescription>
                  Grant an existing registered user access to {activeOrganization?.name ?? 'this workspace'}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleAddMember} className="space-y-4">
                  {memberError && <ErrorBanner title="Membership error" message={memberError} />}
                  <div className="grid gap-3 sm:grid-cols-3">
                    <div className="space-y-1.5 sm:col-span-2">
                      <Label htmlFor="member-email">User Email</Label>
                      <Input
                        id="member-email"
                        type="email"
                        required
                        disabled={!canManageOrg}
                        value={memberEmail}
                        onChange={(e) => setMemberEmail(e.target.value)}
                        placeholder="colleague@company.com"
                      />
                    </div>
                    <div className="space-y-1.5">
                      <Label htmlFor="member-role">Role</Label>
                      <Select
                        value={memberRole}
                        onValueChange={(value) =>
                          setMemberRole(value as Exclude<OrganizationRole, 'owner'>)
                        }
                        disabled={!canManageOrg}
                      >
                        <SelectTrigger id="member-role">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="admin">Admin</SelectItem>
                          <SelectItem value="member">Member</SelectItem>
                          <SelectItem value="viewer">Viewer</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                  </div>
                  <Button type="submit" disabled={!canManageOrg || addMember.isPending}>
                    {addMember.isPending ? 'Adding...' : 'Add Member'}
                  </Button>
                </form>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Organization Members</CardTitle>
              <CardDescription>
                Active memberships and RBAC roles for {activeOrganization?.name ?? 'selected workspace'}
              </CardDescription>
            </CardHeader>
            <CardContent className="p-0">
              {membersQuery.isLoading ? (
                <div className="p-5">
                  <LoadingState label="Loading organization members..." />
                </div>
              ) : membersQuery.isError ? (
                <div className="p-5">
                  <ErrorBanner
                    message={membersQuery.error?.message || 'Unable to load members'}
                    onRetry={() => void membersQuery.refetch()}
                  />
                </div>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Name</TableHead>
                      <TableHead>Email</TableHead>
                      <TableHead>Role</TableHead>
                      <TableHead>Joined</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {(membersQuery.data ?? []).map((member) => (
                      <TableRow key={member.id}>
                        <TableCell className="font-medium text-slate-100">
                          {member.full_name}
                        </TableCell>
                        <TableCell className="font-mono text-xs text-slate-300">
                          {member.email}
                        </TableCell>
                        <TableCell>
                          <Badge variant={member.role === 'owner' ? 'default' : 'muted'}>
                            {member.role}
                          </Badge>
                        </TableCell>
                        <TableCell className="font-mono text-xs text-slate-400 tabular-nums">
                          {formatTimestamp(member.created_at)}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="diagnostics" className="space-y-6">
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Server className="h-4 w-4 text-blue-400" aria-hidden="true" />
                <CardTitle>Infrastructure Health Probes</CardTitle>
              </div>
              <CardDescription>
                Real-time connectivity checks against FastAPI, PostgreSQL, and Redis
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex items-center justify-between rounded-md border border-border bg-[#0d1524] p-4">
                <div>
                  <p className="text-sm font-medium text-slate-100">API Gateway (FastAPI)</p>
                  <p className="font-mono text-xs text-slate-400">
                    {apiHealth.data
                      ? `${apiHealth.data.service} v${apiHealth.data.version} · ${apiHealth.data.environment}`
                      : 'Checking /api/v1/health'}
                  </p>
                </div>
                <HealthBadge
                  status={
                    apiHealth.isLoading
                      ? 'checking'
                      : apiHealth.data?.status === 'healthy'
                        ? 'healthy'
                        : 'unhealthy'
                  }
                />
              </div>

              <div className="flex items-center justify-between rounded-md border border-border bg-[#0d1524] p-4">
                <div>
                  <p className="text-sm font-medium text-slate-100">PostgreSQL Database</p>
                  <p className="font-mono text-xs text-slate-400">/api/v1/health/database</p>
                </div>
                <HealthBadge
                  status={
                    dbHealth.isLoading
                      ? 'checking'
                      : dbHealth.data?.status === 'healthy'
                        ? 'healthy'
                        : 'unhealthy'
                  }
                  latencyMs={dbHealth.data?.latency_ms}
                />
              </div>

              <div className="flex items-center justify-between rounded-md border border-border bg-[#0d1524] p-4">
                <div>
                  <p className="text-sm font-medium text-slate-100">Redis Cache & Broker</p>
                  <p className="font-mono text-xs text-slate-400">/api/v1/health/redis</p>
                </div>
                <HealthBadge
                  status={
                    redisHealth.isLoading
                      ? 'checking'
                      : redisHealth.data?.status === 'healthy'
                        ? 'healthy'
                        : 'unhealthy'
                  }
                  latencyMs={redisHealth.data?.latency_ms}
                />
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between gap-4">
              <div>
                <div className="flex items-center gap-2">
                  <Shield className="h-4 w-4 text-blue-400" aria-hidden="true" />
                  <CardTitle>Proxy Infrastructure (DataImpulse)</CardTitle>
                </div>
                <CardDescription>
                  Sanitized proxy gateway availability and country routing configuration (credentials
                  never exposed)
                </CardDescription>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={probingProxy || !proxyHealthQuery.data?.configured}
                onClick={async () => {
                  setProbingProxy(true)
                  try {
                    const result = await collectionService.getProxyHealth(true)
                    setLiveProxyResult(result)
                  } finally {
                    setProbingProxy(false)
                  }
                }}
              >
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                {probingProxy ? 'Probing...' : 'Run Gateway Probe'}
              </Button>
            </CardHeader>
            <CardContent className="space-y-4">
              {(() => {
                const proxy = liveProxyResult ?? proxyHealthQuery.data
                if (proxyHealthQuery.isLoading) {
                  return <LoadingState label="Checking proxy status..." />
                }
                if (!proxy) {
                  return <ErrorBanner message="Unable to retrieve proxy status" />
                }
                return (
                  <>
                    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
                      <div className="rounded-md border border-border bg-[#0d1524] p-3">
                        <p className="text-slate-400">Configuration</p>
                        <div className="mt-1.5">
                          <Badge variant={proxy.configured ? 'success' : 'muted'}>
                            {proxy.configured ? 'Configured' : 'Unconfigured'}
                          </Badge>
                        </div>
                      </div>
                      <div className="rounded-md border border-border bg-[#0d1524] p-3">
                        <p className="text-slate-400">Health Status</p>
                        <div className="mt-1.5">
                          <Badge
                            variant={
                              proxy.health_status === 'healthy'
                                ? 'success'
                                : proxy.health_status === 'unhealthy'
                                  ? 'danger'
                                  : 'muted'
                            }
                          >
                            {proxy.health_status}
                          </Badge>
                        </div>
                      </div>
                      <div className="rounded-md border border-border bg-[#0d1524] p-3">
                        <p className="text-slate-400">Gateway</p>
                        <p className="mt-1.5 font-mono text-slate-200">
                          {proxy.gateway_host}:{proxy.rotating_port} ({proxy.protocol})
                        </p>
                      </div>
                      <div className="rounded-md border border-border bg-[#0d1524] p-3">
                        <p className="text-slate-400">Timeout / Concurrency</p>
                        <p className="mt-1.5 font-mono text-slate-200">
                          {proxy.timeout_seconds}s · max {proxy.max_concurrency}
                        </p>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="text-slate-400">Allowed Countries:</span>
                      {proxy.allowed_countries.map((code) => (
                        <Badge key={code} variant="default">
                          {code}
                        </Badge>
                      ))}
                    </div>

                    {proxy.probe_result && (
                      <p className="font-mono text-xs text-slate-300">
                        Last probe ({proxy.probe_result.country_code ?? 'ANY'}):{' '}
                        {proxy.probe_result.reachable
                          ? `Reachable in ${proxy.probe_result.latency_ms} ms`
                          : `Failed — ${proxy.probe_result.error}`}
                      </p>
                    )}
                  </>
                )
              })()}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="sessions">
          <ActiveSessionsPanel />
        </TabsContent>

        <TabsContent value="sso">
          {activeOrganization && (
            <EnterpriseSsoPanel
              organizationId={activeOrganization.id}
              canManage={canManageOrg}
            />
          )}
        </TabsContent>

        <TabsContent value="governance">
          {activeOrganization && (
            <GovernancePolicyAuditPanel
              organizationId={activeOrganization.id}
              canManage={canManageOrg}
            />
          )}
        </TabsContent>
      </Tabs>
    </div>
  )
}
