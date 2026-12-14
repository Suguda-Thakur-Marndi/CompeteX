import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { marketService } from '@/services/marketService'
import type { MarketCreatePayload, MarketUpdatePayload } from '@/types/market'

export function useMarkets(activeOnly = false) {
  return useQuery({
    queryKey: ['markets', { activeOnly }],
    queryFn: () => marketService.list(activeOnly),
  })
}

export function useCreateMarket() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: MarketCreatePayload) => marketService.create(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['markets'] })
    },
  })
}

export function useUpdateMarket() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ marketId, payload }: { marketId: string; payload: MarketUpdatePayload }) =>
      marketService.update(marketId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['markets'] })
      void queryClient.invalidateQueries({ queryKey: ['projects'] })
    },
  })
}
