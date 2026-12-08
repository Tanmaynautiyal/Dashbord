import { useQuery } from '@tanstack/react-query'
import { authService } from '../services/authService'

export function useEmailStatus(enabled = true) {
  return useQuery({
    queryKey: ['email-status'],
    queryFn: authService.getEmailStatus,
    enabled,
    staleTime: 30_000,
    retry: false,
  })
}
