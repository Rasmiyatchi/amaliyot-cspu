import { HTTPError } from "ky";
import { CheckCircle2, KeyRound, Loader2, MailCheck, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { forgotPassword } from "@/lib/api/profile";

type Props = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSuccess?: (username: string) => void;
};

export function ForgotPasswordDialog({ open, onOpenChange, onSuccess }: Props) {
  const { t } = useTranslation();
  const [username, setUsername] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{ message: string; masked_email: string } | null>(null);

  const handleReset = () => {
    setUsername("");
    setError(null);
    setResult(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = username.trim();
    if (!trimmed) {
      setError(t("forgotPassword.usernameRequired", "Amaliyot ID (login) ni kiriting"));
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const res = await forgotPassword(trimmed);
      setResult(res);
      toast.success(res.message);
      if (onSuccess) {
        onSuccess(trimmed);
      }
    } catch (err) {
      if (err instanceof HTTPError) {
        setError(err.message);
      } else {
        setError(t("common.unexpectedError", "Kutilmagan xatolik yuz berdi"));
      }
    } finally {
      setLoading(false);
    }
  };

  const handleClose = (nextOpen: boolean) => {
    if (!nextOpen) {
      handleReset();
    }
    onOpenChange(nextOpen);
  };

  return (
    <Dialog open={open} onOpenChange={handleClose}>
      <DialogContent className="max-w-md p-5 sm:p-6">
        <DialogHeader className="space-y-2 text-left">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
              <KeyRound className="h-5 w-5" />
            </div>
            <div>
              <DialogTitle className="text-lg font-bold sm:text-xl">
                {t("forgotPassword.title", "Parolni tiklash")}
              </DialogTitle>
              <DialogDescription className="text-xs sm:text-sm text-muted-foreground">
                {t(
                  "forgotPassword.subtitle",
                  "Tasdiqlangan emailingizga bir martalik vaqtinchalik parol yuboriladi."
                )}
              </DialogDescription>
            </div>
          </div>
        </DialogHeader>

        {result ? (
          <div className="space-y-4 py-2">
            <div className="rounded-xl border border-emerald-500/20 bg-emerald-500/5 p-4 text-center space-y-2">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                <MailCheck className="h-6 w-6" />
              </div>
              <h3 className="font-semibold text-foreground text-sm sm:text-base">
                {t("forgotPassword.sentSuccessTitle", "Vaqtinchalik parol yuborildi!")}
              </h3>
              <p className="text-xs sm:text-sm text-muted-foreground leading-relaxed">
                {t("forgotPassword.sentSuccessDescPart1", "Parol quyidagi manzilga yuborildi:")}{" "}
                <strong className="text-foreground font-mono">{result.masked_email}</strong>.
              </p>
            </div>

            <Alert className="text-xs">
              <CheckCircle2 className="h-4 w-4 text-primary" />
              <AlertDescription>
                {t(
                  "forgotPassword.tempPasswordNote",
                  "Vaqtinchalik parol 15 daqiqa davomida amal qiladi. Tizimga kirishingiz bilan yangi o'z parolingizni o'rnatishingiz so'raladi."
                )}
              </AlertDescription>
            </Alert>

            <DialogFooter className="pt-2">
              <Button
                type="button"
                className="w-full"
                onClick={() => handleClose(false)}
              >
                {t("forgotPassword.backToLogin", "Kirish oynasiga qaytish")}
              </Button>
            </DialogFooter>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4 py-2">
            <div className="space-y-2">
              <Label htmlFor="forgot-username" className="text-xs sm:text-sm">
                {t("forgotPassword.usernameLabel", "Talaba ID (12 xonali Amaliyot ID yoki Login)")} *
              </Label>
              <Input
                id="forgot-username"
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value.trim())}
                placeholder="Masalan: 382211100000"
                autoComplete="username"
                disabled={loading}
                autoFocus
              />
              <p className="text-[11px] text-muted-foreground">
                {t(
                  "forgotPassword.usernameHint",
                  "Faqat profilda tasdiqlangan emaili mavjud talabalar uchun ishlaydi."
                )}
              </p>
            </div>

            {error && (
              <Alert variant="destructive" className="py-2.5 text-xs">
                <ShieldAlert className="h-4 w-4" />
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            )}

            <DialogFooter className="flex-col sm:flex-row gap-2 pt-2">
              <Button
                type="button"
                variant="outline"
                disabled={loading}
                onClick={() => handleClose(false)}
                className="w-full sm:w-auto"
              >
                {t("common.cancel", "Bekor qilish")}
              </Button>
              <Button
                type="submit"
                disabled={loading || !username.trim()}
                className="w-full sm:w-auto gap-1.5"
              >
                {loading && <Loader2 className="h-4 w-4 animate-spin" />}
                {t("forgotPassword.submitBtn", "Parolni emailga yuborish")}
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

