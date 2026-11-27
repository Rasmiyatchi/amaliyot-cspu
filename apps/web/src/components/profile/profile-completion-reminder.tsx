import { ArrowRight, UserRoundPen } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { CompleteProfileDialog } from "@/components/profile/complete-profile-dialog";
import type { User } from "@/stores/auth";

const STORAGE_PREFIX = "chdpu.profileReminder.";

/** Oyna shu login uchun yopilganmi — kalit qiymati login vaqti, har yangi login'da qayta chiqadi. */
function readDismissed(user: User): boolean {
  try {
    return localStorage.getItem(STORAGE_PREFIX + user.id) === (user.last_login_at ?? "");
  } catch {
    return false;
  }
}

function writeDismissed(user: User): void {
  try {
    localStorage.setItem(STORAGE_PREFIX + user.id, user.last_login_at ?? "");
  } catch {
    /* saqlab bo'lmasa — oyna faqat shu sahifa yuklanishida yopiq qoladi */
  }
}

/**
 * Profili to'liq bo'lmagan talaba uchun eslatma (2026-11-26): BLOKLAMAYDI.
 * Har login'dan keyin to'ldirish oynasi bir marta chiqadi; "Keyinroq" bosilsa yopiladi va
 * sahifa tepasida eslatma qoladi. Profil to'liq bo'lgach komponent umuman ko'rsatilmaydi.
 */
export function ProfileCompletionReminder({ user }: { user: User }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(() => !readDismissed(user));

  const onOpenChange = (next: boolean) => {
    setOpen(next);
    if (!next) writeDismissed(user);
  };

  const missing = [
    !user.avatar_url?.trim() && t("completeProfile.missingAvatar"),
    !user.phone?.trim() && t("completeProfile.missingPhone"),
    !(user.email && user.is_email_verified) && t("completeProfile.missingEmail"),
  ].filter(Boolean);

  return (
    <>
      <div className="container mx-auto max-w-3xl px-3 pt-4 sm:px-6">
        <Alert className="border-amber-500/30 bg-amber-500/5">
          <UserRoundPen className="h-4 w-4 text-amber-600 dark:text-amber-400" />
          <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm">
              <span className="font-medium">{t("completeProfile.reminderTitle")}</span>
              {missing.length > 0 && (
                <span className="text-muted-foreground">
                  {" "}
                  {t("completeProfile.reminderMissing", { items: missing.join(", ") })}
                </span>
              )}
            </span>
            <Button size="sm" variant="outline" onClick={() => setOpen(true)} className="gap-1">
              {t("completeProfile.reminderAction")}
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          </AlertDescription>
        </Alert>
      </div>
      <CompleteProfileDialog open={open} onOpenChange={onOpenChange} />
    </>
  );
}
