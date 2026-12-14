export interface ApiHealth {
  status: 'healthy'
  service: string
  version: string
  environment: string
  timestamp: string
}

export interface DependencyHealth {
  service: 'database' | 'redis'
  status: 'healthy' | 'unhealthy'
  latency_ms: number
  timestamp: string
  detail?: string | null
}
