import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Activity,
  CheckCircle2,
  KeyRound,
  Layers,
  Plug,
  ShieldAlert,
  ShieldCheck,
  Trash2,
} from 'lucide-react'
import { EmptyState } from '@/components/EmptyState'
import { ErrorBanner, LoadingState } from '@/components/StatePanels'
import { StatCard } from '@/components/StatCard'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useAuth } from '@/hooks/useAuth'
import {
  useConnectorConfigurations,
  useConnectorRegistry,
  useCreateConnectorConfig,
  useDeleteConnectorConfig,
  useTestConnectorConnection,
} from '@/hooks/useConnectors'
import { ConnectorLifecycleBadge } from '@/modules/connectors/LifecycleBadge'
import type { ConnectorCategory, ConnectorRegistryItem } from '@/types/connector'

const CATEGORY_LABELS: Record<ConnectorCategory, string> = {
  product_catalog: 'Product Catalog',
  search_shopping: 'Search & Shopping',
  merchant_feed: 'Merchant Feeds',
  review_intelligence: 'Review Providers',
  currency_geo: 'FX & Geo Metadata',
}

const CATEGORIES: Array<{ value: 'all' | ConnectorCategory; label: string }> = [
  { value: 'all', label: 'All Providers' },
  { value: 'product_catalog', label: 'Product Catalogs' },
  { value: 'search_shopping', label: 'Search & Shopping' },
  { value: 'merchant_feed', label: 'Merchant Feeds' },
  { value: 'review_intelligence', label: 'Reviews' },
  { value: 'currency_geo', label: 'FX & Geo' },
]

export function ConnectorMarketplaceModule() {
  const { activeOrganization } = useAuth()
  const orgId = activeOrganization?.id

  const registryQuery = useConnectorRegistry(orgId)
  const configsQuery = useConnectorConfigurations(orgId)

  const createConfig = useCreateConnectorConfig()
  const deleteConfig = useDeleteConnectorConfig()
  const testConnection = useTestConnectorConnection()

  const [categoryFilter, setCategoryFilter] = useState<'all' | ConnectorCategory>('all')
  const [selectedProvider, setSelectedProvider] = useState<ConnectorRegistryItem | null>(null)
  const [cfgName, setCfgName] = useState('')
  const [targetUrl, setTargetUrl] = useState('')
  const [allowedDomains, setAllowedDomains] = useState('')
  const [credValues, setCredValues] = useState<Record<string, string>>({})
  const [permissionGranted, setPermissionGranted] = useState(false)
  const [permissionNote, setPermissionNote] = useState('')
  const [formError, setFormError] = useState<string | null>(null)
  const [actionMsg, setActionMsg] = useState<string | null>(null)

  if (registryQuery.isLoading || configsQuery.isLoading) {
    return <LoadingState label="Loading multi-source connector registry..." />
  }

  const err = registryQuery.error || configsQuery.error
  if (err) {
    return (
      <ErrorBanner
        title="Unable to load connector ecosystem"
        message={err instanceof Error ? err.message : 'Unexpected backend error.'}
        onRetry={() => {
          void registryQuery.refetch()
          void configsQuery.refetch()
        }}
      />
    )
  }

  const registry = registryQuery.data ?? []
  const configs = configsQuery.data ?? []
  const activeCount = configs.filter((c) => c.lifecycle_state === 'ACTIVE').length
  const permissionPending = configs.filter(
    (c) =>
      c.lifecycle_state === 'PERMISSION_REQUIRED' ||
      c.lifecycle_state === 'AUTHENTICATION_REQUIRED',
  ).length

  const filteredRegistry =
    categoryFilter === 'all' ? registry : registry.filter((r) => r.category === categoryFilter)

  const openModalFor = (item: ConnectorRegistryItem) => {
    setSelectedProvider(item)
    setCfgName(`${item.provider_name} Integration`)
    setTargetUrl('')
    setAllowedDomains('')
    setCredValues({})
    setPermissionGranted(false)
    setPermissionNote('')
    setFormError(null)
  }

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedProvider || !orgId) return
    setFormError(null)
    if (cfgName.trim().length < 2) {
      setFormError('Configuration name must be at least 2 characters.')
      return
    }
    const domainList = allowedDomains
      .split(',')
      .map((s) => s.trim().toLowerCase())
      .filter(Boolean)

    try {
      await createConfig.mutateAsync({
        organizationId: orgId,
        connectorKey: selectedProvider.connector_key,
        name: cfgName.trim(),
        configSettings: targetUrl.trim() ? { target_url: targetUrl.trim() } : {},
        credentials: credValues,
        allowedDomains: domainList,
        policy: {
          permission_granted: permissionGranted,
          permission_evidence_note: permissionNote.trim() || null,
          allowed_domains: domainList,
        },
      })
      setSelectedProvider(null)
      setActionMsg('Configuration saved cleanly. Test connectivity before activation.')
    } catch (submitErr) {
      setFormError(submitErr instanceof Error ? submitErr.message : 'Unable to save connector.')
    }
  }

  return (
    <div className="min-w-0 space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="Registered Providers"
          value={registry.length}
          hint="Canonical multi-source adapters"
          icon={Layers}
        />
        <StatCard
          label="Verified Active"
          value={activeCount}
          hint="Passed live connectivity check"
          icon={CheckCircle2}
        />
        <StatCard
          label="Org Configurations"
          value={configs.length}
          hint="Tenant-isolated connectors"
          icon={Plug}
        />
        <StatCard
          label="Permission / Auth Gate"
          value={permissionPending}
          hint="Awaiting policy or secret key"
          icon={ShieldAlert}
        />
      </div>

      {actionMsg && (
        <div
          role="status"
          className="rounded-md border border-blue-500/40 bg-blue-950/30 px-4 py-2.5 text-xs text-blue-200"
        >
          {actionMsg}
        </div>
      )}

      {/* Tenant Connector Configurations */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Organization Connector Configurations</CardTitle>
          <CardDescription>
            Saved connectors remain CONFIGURED or PERMISSION_REQUIRED until verified by Test
            Connection. Secrets are encrypted at rest and never exposed in API responses.
          </CardDescription>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          {configs.length === 0 ? (
            <EmptyState
              icon={Plug}
              title="No connector configurations yet"
              description="Configure a permitted provider below with Source Policy approval to begin verified collection."
            />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Provider</TableHead>
                  <TableHead>Lifecycle State</TableHead>
                  <TableHead>Credentials</TableHead>
                  <TableHead>Permission Policy</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {configs.map((cfg) => (
                  <TableRow key={cfg.id}>
                    <TableCell>
                      <Link
                        to={`/connectors/${cfg.id}`}
                        className="font-medium text-blue-300 hover:underline"
                      >
                        {cfg.name}
                      </Link>
                      {cfg.last_error && (
                        <p className="mt-0.5 max-w-xs truncate text-[11px] text-red-400">
                          {cfg.last_error}
                        </p>
                      )}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-300">
                      {cfg.connector_key}
                    </TableCell>
                    <TableCell>
                      <ConnectorLifecycleBadge state={cfg.lifecycle_state} />
                    </TableCell>
                    <TableCell className="text-xs text-slate-300">
                      {cfg.has_credentials ? (
                        <span className="inline-flex items-center gap-1 font-mono text-emerald-300">
                          <KeyRound className="h-3 w-3" aria-hidden="true" />
                          {cfg.credential_hint || 'encrypted'}
                        </span>
                      ) : (
                        <span className="text-slate-400">None stored</span>
                      )}
                    </TableCell>
                    <TableCell>
                      {cfg.policy?.permission_granted ? (
                        <Badge variant="success">Permitted</Badge>
                      ) : (
                        <Badge variant="warning">Unverified Policy</Badge>
                      )}
                    </TableCell>
                    <TableCell className="text-right">
                      <div className="flex justify-end gap-2">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={testConnection.isPending || !orgId}
                          onClick={async () => {
                            if (!orgId) return
                            const res = await testConnection.mutateAsync({
                              configurationId: cfg.id,
                              organizationId: orgId,
                            })
                            setActionMsg(`${cfg.name}: ${res.status} — ${res.message}`)
                          }}
                        >
                          <Activity className="h-3.5 w-3.5" aria-hidden="true" />
                          Test
                        </Button>
                        <Button type="button" size="sm" variant="outline" asChild>
                          <Link to={`/connectors/${cfg.id}`}>Detail</Link>
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          aria-label={`Delete configuration ${cfg.name}`}
                          disabled={deleteConfig.isPending || !orgId}
                          onClick={() => {
                            if (!orgId) return
                            void deleteConfig.mutateAsync({
                              configurationId: cfg.id,
                              organizationId: orgId,
                            })
                          }}
                        >
                          <Trash2 className="h-3.5 w-3.5 text-red-400" aria-hidden="true" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Connector Marketplace Catalog */}
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-slate-100">Connector Marketplace</h2>
            <p className="text-xs text-slate-400">
              Every connector declares explicit domain, auth, country, and permission contracts.
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {CATEGORIES.map((cat) => (
              <Button
                key={cat.value}
                type="button"
                size="sm"
                variant={categoryFilter === cat.value ? 'default' : 'outline'}
                onClick={() => setCategoryFilter(cat.value)}
              >
                {cat.label}
              </Button>
            ))}
          </div>
        </div>

        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {filteredRegistry.map((item) => (
            <Card key={item.connector_key} className="flex flex-col justify-between bg-[#0d1524]">
              <CardHeader className="space-y-2 pb-3">
                <div className="flex items-start justify-between gap-2">
                  <Badge variant="muted">{CATEGORY_LABELS[item.category] ?? item.category}</Badge>
                  <ConnectorLifecycleBadge state={item.org_lifecycle_state} />
                </div>
                <CardTitle className="text-sm text-slate-100">{item.name}</CardTitle>
                <CardDescription className="text-xs text-slate-400">
                  {item.permission_requirements}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 pt-0 text-xs">
                <div className="space-y-1 text-slate-300">
                  <p>
                    <span className="text-slate-400">Markets:</span>{' '}
                    <span className="font-mono">{item.supported_countries.join(', ')}</span>
                  </p>
                  <p>
                    <span className="text-slate-400">Data Types:</span>{' '}
                    {item.supported_data_categories.join(', ')}
                  </p>
                  <p>
                    <span className="text-slate-400">Auth:</span>{' '}
                    {item.auth_requirements.length > 0
                      ? item.auth_requirements.join(', ')
                      : 'None / Public Contract'}
                  </p>
                  <p>
                    <span className="text-slate-400">Rate Limit:</span>{' '}
                    <span className="font-mono">{item.rate_limit_rpm} req/min</span>
                  </p>
                </div>
                <div className="flex items-center justify-between gap-2 border-t border-border/60 pt-3">
                  <Button type="button" size="sm" variant="outline" asChild>
                    <Link to={`/connectors/${item.connector_key}`}>Capabilities</Link>
                  </Button>
                  <Button type="button" size="sm" onClick={() => openModalFor(item)}>
                    Configure Provider
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      </div>

      {/* Configure Provider Modal */}
      <Dialog
        open={Boolean(selectedProvider)}
        onOpenChange={(open) => {
          if (!open) setSelectedProvider(null)
        }}
      >
        <DialogContent className="max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Configure {selectedProvider?.provider_name}</DialogTitle>
            <DialogDescription>{selectedProvider?.permission_requirements}</DialogDescription>
          </DialogHeader>

          {selectedProvider && (
            <form onSubmit={handleSaveConfig} className="space-y-4">
              {formError && (
                <div
                  role="alert"
                  className="rounded-md border border-red-500/40 bg-red-950/30 p-3 text-xs text-red-200"
                >
                  {formError}
                </div>
              )}

              <div className="space-y-1.5">
                <Label htmlFor="conn-cfg-name">Configuration Name</Label>
                <Input
                  id="conn-cfg-name"
                  value={cfgName}
                  onChange={(e) => setCfgName(e.target.value)}
                />
              </div>

              {selectedProvider.requires_target_url && (
                <div className="space-y-1.5">
                  <Label htmlFor="conn-target-url">Permitted Target URL (https://)</Label>
                  <Input
                    id="conn-target-url"
                    value={targetUrl}
                    onChange={(e) => setTargetUrl(e.target.value)}
                    placeholder="https://merchant.example.com/products.json"
                  />
                </div>
              )}

              <div className="space-y-1.5">
                <Label htmlFor="conn-allowed-domains">Allowed Domains (comma-separated)</Label>
                <Input
                  id="conn-allowed-domains"
                  value={allowedDomains}
                  onChange={(e) => setAllowedDomains(e.target.value)}
                  placeholder="e.g., store.figma.com"
                />
              </div>

              {selectedProvider.auth_requirements.map((fieldKey) => (
                <div key={fieldKey} className="space-y-1.5">
                  <Label htmlFor={`conn-cred-${fieldKey}`}>
                    Encrypted Credential: <span className="font-mono">{fieldKey}</span>
                  </Label>
                  <Input
                    id={`conn-cred-${fieldKey}`}
                    type="password"
                    autoComplete="off"
                    value={credValues[fieldKey] || ''}
                    onChange={(e) =>
                      setCredValues((prev) => ({ ...prev, [fieldKey]: e.target.value }))
                    }
                    placeholder={`Enter ${fieldKey} (encrypted via Fernet)`}
                  />
                </div>
              ))}

              <div className="space-y-2 rounded-md border border-slate-700/80 bg-[#0b1322] p-3">
                <label className="flex items-start gap-2 text-xs text-slate-200 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={permissionGranted}
                    onChange={(e) => setPermissionGranted(e.target.checked)}
                    className="mt-0.5"
                  />
                  <span>
                    <ShieldCheck className="mr-1 inline h-3.5 w-3.5 text-emerald-400" />I attest that
                    automated access complies with provider Terms, licensing, and Source Policy.
                  </span>
                </label>
                <Input
                  aria-label="Permission evidence note"
                  value={permissionNote}
                  onChange={(e) => setPermissionNote(e.target.value)}
                  placeholder="Optional permission / license reference note"
                />
              </div>

              <div className="flex justify-end gap-2">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setSelectedProvider(null)}
                >
                  Cancel
                </Button>
                <Button type="submit" disabled={createConfig.isPending}>
                  {createConfig.isPending ? 'Saving...' : 'Save Configuration'}
                </Button>
              </div>
            </form>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
