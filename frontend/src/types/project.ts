import type { Market } from './market'

export type ProjectStatus = 'draft' | 'configured' | 'archived'

export interface ResearchProject {
  id: string
  organization_id: string
  market_id: string | null
  created_by_id: string | null
  name: string
  slug: string
  description: string | null
  target_category: string | null
  status: ProjectStatus
  market: Market | null
  created_at: string
  updated_at: string
}

export interface ResearchProjectCreatePayload {
  organization_id: string
  market_id?: string | null
  name: string
  description?: string | null
  target_category?: string | null
  status?: ProjectStatus
}

export interface ResearchProjectUpdatePayload {
  market_id?: string | null
  name?: string
  description?: string | null
  target_category?: string | null
  status?: ProjectStatus
}
