import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { UUID } from "@/lib/api/types";

// Faol sessiya (qurilma) — TZ item 11.
export type Session = {
  session_id: UUID;
  user_agent: string | null;
  ip_address: string | null;
  created_at: string;
  last_used_at: string;
  is_current: boolean;
};

const sessionKeys = {
  all: ["sessions"] as const,
};

export function useSessions(enabled = true) {
  return useQuery({
    queryKey: sessionKeys.all,
    enabled,
    queryFn: () => api.get("v1/auth/sessions").json<Session[]>(),
  });
}

export function useRevokeSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (sessionId: UUID) =>
      api.post(`v1/auth/sessions/${sessionId}/revoke`).then(() => undefined),
    onSuccess: () => qc.invalidateQueries({ queryKey: sessionKeys.all }),
  });
}

export function useRevokeOtherSessions() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post("v1/auth/sessions/revoke-others").json<{ revoked: number }>(),
    onSuccess: () => qc.invalidateQueries({ queryKey: sessionKeys.all }),
  });
}
