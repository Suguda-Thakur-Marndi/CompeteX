export interface ApiErrorDetail {
  loc?: (string | number)[]
  msg: string
  type?: string
}

export interface ApiErrorPayload {
  error: {
    code: string
    message: string
    details?: ApiErrorDetail[] | Record<string, unknown>
    request_id?: string
  }
}
