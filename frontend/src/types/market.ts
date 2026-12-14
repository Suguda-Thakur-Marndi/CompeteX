export interface Market {
  id: string
  code: string
  name: string
  country_code: string
  currency_code: string
  region: string
  marketplace_domain: string | null
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface MarketCreatePayload {
  code: string
  name: string
  country_code: string
  currency_code: string
  region: string
  marketplace_domain?: string | null
  is_active?: boolean
}

export interface MarketUpdatePayload {
  name?: string
  marketplace_domain?: string | null
  is_active?: boolean
}
