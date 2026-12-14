export type OrganizationRole = 'owner' | 'admin' | 'member' | 'viewer'

export interface OrganizationSummary {
  id: string
  name: string
  slug: string
  owner_id: string
  role: OrganizationRole
  created_at: string
  updated_at: string
}

export interface Organization {
  id: string
  name: string
  slug: string
  owner_id: string
  created_at: string
  updated_at: string
}

export interface OrganizationMember {
  id: string
  organization_id: string
  user_id: string
  email: string
  full_name: string
  role: OrganizationRole
  created_at: string
}
