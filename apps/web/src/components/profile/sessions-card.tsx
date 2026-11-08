import { Loader2, LogOut, Monitor } from "lucide-react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { dateLocale } from "@/i18n";
import { useRevokeOtherSessions, useRevokeSession, useSessions } from "@/lib/api/sessions";

/**
 * Admin profilida: faol sessiyalar (qurilmalar) ro'yxati va ularni uzish (TZ item 11).
 * Uzilgan sessiya server tomonidan haqiqiy emas deb hisoblanadi — access token ham rad etiladi.
 */
export function SessionsCard() {
  const { t } = useTranslation();
  const { data: sessions, isPending } = useSessions();
  const revoke = useRevokeSession();
  const revokeOthers = useRevokeOtherSessions();

  const fmt = (s: string) => new Date(s).toLocaleString(dateLocale());
  const hasOthers = (sessions ?? []).some((s) => !s.is_current);

  const handleRevoke = async (id: string) => {
    try {
      await revoke.mutateAsync(id);
      toast.success(t("sessions.revokedToast"));
    } catch {
      toast.error(t("common.error"));
    }
  };

  const handleRevokeOthers = async () => {
    try {
      const r = await revokeOthers.mutateAsync();
      toast.success(t("sessions.revokedOthersToast", { count: r.revoked }));
    } catch {
      toast.error(t("common.error"));
    }
  };

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-2 pb-3">
        <CardTitle className="text-base">{t("sessions.title")}</CardTitle>
        {hasOthers && (
          <Button
            size="sm"
            variant="outline"
            onClick={() => void handleRevokeOthers()}
            disabled={revokeOthers.isPending}
          >
            {revokeOthers.isPending ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <LogOut className="h-4 w-4" />
            )}
            {t("sessions.revokeOthers")}
          </Button>
        )}
      </CardHeader>
      <CardContent className="space-y-2">
        <p className="text-xs text-muted-foreground">{t("sessions.hint")}</p>
        {isPending && <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}
        {sessions?.map((s) => (
          <div
            key={s.session_id}
            className="flex items-center gap-3 rounded-md border border-border p-2.5"
          >
            <Monitor className="h-4 w-4 shrink-0 text-muted-foreground" />
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium">
                {s.user_agent || t("sessions.unknownDevice")}
              </div>
              <div className="truncate text-xs text-muted-foreground">
                {s.ip_address || "—"} · {t("sessions.lastUsed", { date: fmt(s.last_used_at) })}
              </div>
            </div>
            {s.is_current ? (
              <Badge variant="success">{t("sessions.current")}</Badge>
            ) : (
              <Button
                size="sm"
                variant="ghost"
                className="text-destructive"
                onClick={() => void handleRevoke(s.session_id)}
                disabled={revoke.isPending}
              >
                {t("sessions.revoke")}
              </Button>
            )}
          </div>
        ))}
      </CardContent>
    </Card>
  );
}
