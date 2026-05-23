import { useQuery } from '@tanstack/react-query';
import { getActiveConnection } from '../api/connections';

export function useActiveConnection({ enabled = true } = {}) {
  return useQuery({
    queryKey: ['activeConnection'],
    queryFn: getActiveConnection,
    staleTime: 60_000,
    enabled,
  });
}
