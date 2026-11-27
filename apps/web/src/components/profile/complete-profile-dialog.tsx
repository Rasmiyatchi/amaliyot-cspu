import { HTTPError } from "ky";
import {
  Camera,
  CheckCircle2,
  Clock,
  Loader2,
  LogOut,
  Mail,
  Phone,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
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
import {
  sendEmailVerificationCode,
  useUpdateProfile,
  useUploadAvatar,
  verifyEmailCode,
} from "@/lib/api/profile";
import { logout } from "@/lib/auth-api";
import { api } from "@/lib/api";
import { useAuthStore, type User } from "@/stores/auth";

type Props = {
  open: boolean;
  /** Yopish ("Keyinroq", X, Esc) — profil to'ldirish majburiy emas, talaba bloklanmaydi */
  onOpenChange: (open: boolean) => void;
};

function formatUzPhone(value: string): string {
  let digits = value.replace(/\D/g, "");
  if (digits.startsWith("998")) {
    digits = digits.slice(3);
  }
  digits = digits.slice(0, 9);

  let formatted = "+998";
  if (digits.length > 0) formatted += " " + digits.slice(0, 2);
  if (digits.length > 2) formatted += " " + digits.slice(2, 5);
  if (digits.length > 5) formatted += " " + digits.slice(5, 7);
  if (digits.length > 7) formatted += " " + digits.slice(7, 9);
  return formatted;
}

function isValidUzPhone(value: string): boolean {
  const digits = value.replace(/\D/g, "");
  return digits.length === 12 && digits.startsWith("998");
}

export function CompleteProfileDialog({ open, onOpenChange }: Props) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);
  const setUser = useAuthStore((s) => s.setUser);

  const uploadAvatar = useUploadAvatar();
  const updateProfile = useUpdateProfile();
  const fileRef = useRef<HTMLInputElement>(null);

  const [phone, setPhone] = useState(user?.phone ? formatUzPhone(user.phone) : "+998 ");
  const [email, setEmail] = useState(user?.email || "");
  const [isEditingEmail, setIsEditingEmail] = useState(!user?.email || !user?.is_email_verified);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [imgError, setImgError] = useState(false);

  // Email verification states
  const [verificationCode, setVerificationCode] = useState("");
  const [codeSent, setCodeSent] = useState(false);
  const [sendingCode, setSendingCode] = useState(false);
  const [verifyingCode, setVerifyingCode] = useState(false);
  const [savingAll, setSavingAll] = useState(false);

  // Timers
  const [resendCountdown, setResendCountdown] = useState(0);
  const [expireCountdown, setExpireCountdown] = useState(0);

  useEffect(() => {
    if (user?.phone) {
      setPhone(formatUzPhone(user.phone));
    }
    if (user?.email) {
      setEmail(user.email);
    }
  }, [user?.phone, user?.email]);

  // Resend cooldown timer
  useEffect(() => {
    if (resendCountdown <= 0) return;
    const timer = setInterval(() => {
      setResendCountdown((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(timer);
  }, [resendCountdown]);

  // Code expiration countdown timer (10 min)
  useEffect(() => {
    if (expireCountdown <= 0) return;
    const timer = setInterval(() => {
      setExpireCountdown((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(timer);
  }, [expireCountdown]);

  if (!user || user.role !== "student") return null;

  const hasAvatar = Boolean(
    previewUrl || (user.avatar_url && user.avatar_url.trim().length > 0)
  );
  const avatarSrc = previewUrl || user.avatar_url;
  const isPhoneValid = isValidUzPhone(phone);
  const isEmailVerified = Boolean(user.is_email_verified && user.email === email.trim());

  const handlePhoneChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const formatted = formatUzPhone(e.target.value);
    setPhone(formatted);
  };

  const handleAvatarSelect = async (file: File | null) => {
    if (!file) return;

    const ext = file.name.split(".").pop()?.toLowerCase() || "";
    const isImage = file.type.startsWith("image/") || ["jpg", "jpeg", "png", "webp"].includes(ext);
    if (!isImage) {
      toast.error(t("completeProfile.avatarTypeErr", "Faqat JPG yoki PNG formatidagi rasm yuklang"));
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      toast.error(t("completeProfile.avatarSizeErr", "Rasm hajmi 5 MB dan oshmasligi kerak"));
      return;
    }

    const localUrl = URL.createObjectURL(file);
    setPreviewUrl(localUrl);
    setImgError(false);

    try {
      const updatedUser = await uploadAvatar.mutateAsync(file);
      setUser(updatedUser);
      toast.success(t("completeProfile.avatarSuccess", "Profil rasmi muvaffaqiyatli yuklandi"));
    } catch (e) {
      setPreviewUrl(null);
      toast.error(e instanceof Error ? e.message : t("common.error"));
    }
  };

  const handleSendCode = async () => {
    const trimmedEmail = email.trim();
    if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      toast.error(t("completeProfile.invalidEmail", "To'g'ri email manzilini kiriting"));
      return;
    }

    setSendingCode(true);
    try {
      const res = await sendEmailVerificationCode(trimmedEmail);
      setCodeSent(true);
      setResendCountdown(60); // 60s cooldown
      setExpireCountdown(res.expires_in || 600); // 10 minutes
      toast.success(res.message || t("completeProfile.codeSentToast", "Tasdiqlash kodi emailingizga yuborildi"));
    } catch (e) {
      toast.error(e instanceof HTTPError ? e.message : t("common.error"));
    } finally {
      setSendingCode(false);
    }
  };

  const handleVerifyCode = async () => {
    const trimmedCode = verificationCode.trim();
    if (trimmedCode.length !== 6) {
      toast.error(t("completeProfile.enterSixDigits", "6 xonali tasdiqlash kodini kiriting"));
      return;
    }

    setVerifyingCode(true);
    try {
      const freshUser = await verifyEmailCode(email.trim(), trimmedCode);
      setUser(freshUser);
      toast.success(t("completeProfile.emailVerified", "Email muvaffaqiyatli tasdiqlandi"));
      setIsEditingEmail(false);
      setCodeSent(false);
      setVerificationCode("");
    } catch (e) {
      toast.error(e instanceof HTTPError ? e.message : t("common.error"));
    } finally {
      setVerifyingCode(false);
    }
  };

  const handleLogout = async () => {
    try {
      await logout();
      navigate("/login", { replace: true });
    } catch {
      navigate("/login", { replace: true });
    }
  };

  const handleSaveAndContinue = async () => {
    if (!hasAvatar) {
      toast.error(t("completeProfile.avatarRequired", "Iltimos, profilingizga rasm yuklang"));
      return;
    }
    if (!isPhoneValid) {
      toast.error(t("completeProfile.phoneRequired", "Iltimos, to'liq telefon raqamingizni kiriting (+998 XX XXX XX XX)"));
      return;
    }
    if (!isEmailVerified) {
      toast.error(t("completeProfile.emailRequired", "Iltimos, email manzilingizni tasdiqlang"));
      return;
    }

    setSavingAll(true);
    try {
      // Telefon raqamini saqlaymiz (email allaqachon tasdiqlashda saqlangan)
      await updateProfile.mutateAsync({
        phone: phone.trim(),
      });
      const freshUser = await api.get("v1/auth/me").json<User>();
      setUser(freshUser);
      toast.success(t("completeProfile.completedSuccess", "Profil ma'lumotlari muvaffaqiyatli saqlandi!"));
    } catch (e) {
      toast.error(e instanceof HTTPError ? e.message : t("common.error"));
    } finally {
      setSavingAll(false);
    }
  };

  const formatTimer = (seconds: number) => {
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`;
  };

  const initials = (user.last_name?.[0] || "") + (user.first_name?.[0] || "");

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        // Tashqariga tasodifiy bosish kiritilgan kod/ma'lumotni yo'qotmasin — yopish X yoki "Keyinroq"
        onPointerDownOutside={(e) => e.preventDefault()}
        className="max-w-lg p-5 sm:p-6"
      >
        <DialogHeader className="space-y-2 text-left">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-amber-500/10 text-amber-600 dark:text-amber-400">
              <ShieldAlert className="h-5 w-5" />
            </div>
            <div>
              <DialogTitle className="text-lg font-bold sm:text-xl">
                {t("completeProfile.dialogTitle", "Profil ma'lumotlarini to'ldirish")}
              </DialogTitle>
              <DialogDescription className="text-xs sm:text-sm text-muted-foreground">
                {t(
                  "completeProfile.dialogDesc",
                  "Platformadan to'liq foydalanish uchun quyidagi ma'lumotlarni to'ldiring."
                )}
              </DialogDescription>
            </div>
          </div>
        </DialogHeader>

        <Alert className="border-amber-500/20 bg-amber-500/5 text-amber-800 dark:text-amber-300 py-2.5">
          <Sparkles className="h-4 w-4 text-amber-600 dark:text-amber-400" />
          <AlertDescription className="text-xs leading-relaxed">
            {t(
              "completeProfile.mandatoryNotice",
              "Profil rasmi, telefon raqami va tasdiqlangan email talab qilinadi. Bu ma'lumotlar amaliyot monitoringi va hisob xavfsizligi uchun zarur."
            )}
          </AlertDescription>
        </Alert>

        <div className="space-y-5 py-1">
          {/* 1. Profil rasmi (Avatar) */}
          <div className="rounded-xl border p-3.5 space-y-3 bg-card">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                1. {t("completeProfile.avatarLabel", "Profil rasmi")} *
              </span>
              {hasAvatar ? (
                <Badge variant="outline" className="gap-1 border-emerald-500/30 text-emerald-600 bg-emerald-500/10">
                  <CheckCircle2 className="h-3 w-3" />
                  {t("completeProfile.uploaded", "Yuklangan")}
                </Badge>
              ) : (
                <Badge variant="outline" className="border-destructive/30 text-destructive bg-destructive/10">
                  {t("completeProfile.requiredBadge", "Majburiy")}
                </Badge>
              )}
            </div>

            <div className="flex items-center gap-4">
              <div className="relative h-16 w-16 shrink-0 rounded-full border-2 border-border overflow-hidden bg-muted">
                {avatarSrc && !imgError ? (
                  <img
                    src={avatarSrc}
                    alt={user.full_name}
                    onError={() => setImgError(true)}
                    className="h-full w-full object-cover"
                  />
                ) : (
                  <div className="flex h-full w-full items-center justify-center font-bold text-muted-foreground text-lg">
                    {initials.toUpperCase()}
                  </div>
                )}
                {uploadAvatar.isPending && (
                  <div className="absolute inset-0 flex items-center justify-center bg-black/40">
                    <Loader2 className="h-5 w-5 animate-spin text-white" />
                  </div>
                )}
              </div>

              <div className="flex-1 space-y-1">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={uploadAvatar.isPending}
                  onClick={() => fileRef.current?.click()}
                  className="gap-2 text-xs"
                >
                  <Camera className="h-3.5 w-3.5" />
                  {hasAvatar
                    ? t("completeProfile.changePhoto", "Rasmni almashtirish")
                    : t("completeProfile.uploadPhoto", "Rasm yuklash")}
                </Button>
                <input
                  ref={fileRef}
                  type="file"
                  accept="image/jpeg,image/png,image/jpg,image/webp"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.currentTarget.files?.[0] || null;
                    void handleAvatarSelect(file).finally(() => {
                      e.currentTarget.value = "";
                    });
                  }}
                />
                <p className="text-[11px] text-muted-foreground">
                  {t("completeProfile.photoHint", "JPG, PNG formatida, maksimal 5 MB")}
                </p>
              </div>
            </div>
          </div>

          {/* 2. Telefon raqami */}
          <div className="rounded-xl border p-3.5 space-y-2.5 bg-card">
            <div className="flex items-center justify-between">
              <Label htmlFor="complete-phone" className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                2. {t("completeProfile.phoneLabel", "Telefon raqami")} *
              </Label>
              {isPhoneValid ? (
                <Badge variant="outline" className="gap-1 border-emerald-500/30 text-emerald-600 bg-emerald-500/10">
                  <CheckCircle2 className="h-3 w-3" />
                  {t("completeProfile.valid", "To'g'ri")}
                </Badge>
              ) : (
                <Badge variant="outline" className="border-destructive/30 text-destructive bg-destructive/10">
                  {t("completeProfile.requiredBadge", "Majburiy")}
                </Badge>
              )}
            </div>

            <div className="relative">
              <Phone className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input
                id="complete-phone"
                type="tel"
                value={phone}
                onChange={handlePhoneChange}
                placeholder="+998 90 123 45 67"
                maxLength={17}
                className="pl-9 font-medium text-sm"
              />
            </div>
            <p className="text-[11px] text-muted-foreground">
              {t("completeProfile.phoneHint", "Format: +998 XX XXX XX XX")}
            </p>
          </div>

          {/* 3. Email manzil va tasdiqlash */}
          <div className="rounded-xl border p-3.5 space-y-3 bg-card">
            <div className="flex items-center justify-between">
              <Label htmlFor="complete-email" className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                3. {t("completeProfile.emailLabel", "Email manzil")} *
              </Label>
              {isEmailVerified ? (
                <Badge variant="outline" className="gap-1 border-emerald-500/30 text-emerald-600 bg-emerald-500/10">
                  <CheckCircle2 className="h-3 w-3" />
                  {t("completeProfile.verified", "Tasdiqlangan")}
                </Badge>
              ) : (
                <Badge variant="outline" className="border-destructive/30 text-destructive bg-destructive/10">
                  {t("completeProfile.notVerified", "Tasdiqlanmagan")}
                </Badge>
              )}
            </div>

            <div className="space-y-2">
              <div className="flex gap-2">
                <div className="relative flex-1">
                  <Mail className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                  <Input
                    id="complete-email"
                    type="email"
                    value={email}
                    disabled={isEmailVerified && !isEditingEmail}
                    onChange={(e) => {
                      setEmail(e.target.value);
                      setCodeSent(false);
                    }}
                    placeholder="talaba@domain.uz"
                    className="pl-9 text-sm"
                  />
                </div>

                {isEmailVerified && !isEditingEmail ? (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setIsEditingEmail(true)}
                    className="text-xs whitespace-nowrap"
                  >
                    {t("completeProfile.changeEmail", "O'zgartirish")}
                  </Button>
                ) : (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={
                      sendingCode ||
                      resendCountdown > 0 ||
                      !email.trim() ||
                      !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())
                    }
                    onClick={handleSendCode}
                    className="text-xs whitespace-nowrap gap-1.5"
                  >
                    {sendingCode && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                    {resendCountdown > 0
                      ? `${resendCountdown}s`
                      : codeSent
                        ? t("completeProfile.resendCode", "Qayta yuborish")
                        : t("completeProfile.sendCode", "Kod yuborish")}
                  </Button>
                )}
              </div>

              {/* Kod kiritish qismi */}
              {codeSent && !isEmailVerified && (
                <div className="rounded-lg border border-dashed border-primary/40 bg-primary/5 p-3 space-y-2.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-foreground">
                      {t("completeProfile.codePrompt", "Emailga kelgan 6 xonali kodni kiriting:")}
                    </span>
                    {expireCountdown > 0 && (
                      <span className="flex items-center gap-1 font-mono text-[11px] text-muted-foreground">
                        <Clock className="h-3 w-3" />
                        {formatTimer(expireCountdown)}
                      </span>
                    )}
                  </div>

                  <div className="flex gap-2">
                    <Input
                      type="text"
                      inputMode="numeric"
                      pattern="[0-9]*"
                      maxLength={6}
                      value={verificationCode}
                      onChange={(e) => setVerificationCode(e.target.value.replace(/\D/g, ""))}
                      placeholder="123456"
                      className="font-mono tracking-widest text-center text-base"
                    />
                    <Button
                      type="button"
                      size="sm"
                      disabled={verifyingCode || verificationCode.length !== 6}
                      onClick={handleVerifyCode}
                      className="gap-1.5 whitespace-nowrap"
                    >
                      {verifyingCode && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                      {t("completeProfile.verifyBtn", "Tasdiqlash")}
                    </Button>
                  </div>

                  <p className="text-[11px] text-muted-foreground">
                    {t(
                      "completeProfile.spamNotice",
                      "Xabar kelmasa, emailingizning «Spam» yoki «Keraksiz xatlar» jildini ham tekshiring."
                    )}
                  </p>
                </div>
              )}
            </div>
          </div>
        </div>

        <DialogFooter className="flex-col sm:flex-row gap-2 pt-2 border-t mt-2">
          <Button
            type="button"
            variant="ghost"
            onClick={handleLogout}
            className="text-xs text-muted-foreground hover:text-destructive gap-1.5 order-3 sm:order-1 sm:mr-auto"
          >
            <LogOut className="h-3.5 w-3.5" />
            {t("common.logout", "Tizimdan chiqish")}
          </Button>

          <Button
            type="button"
            variant="outline"
            onClick={() => onOpenChange(false)}
            className="order-2 sm:order-2"
          >
            {t("completeProfile.later", "Keyinroq")}
          </Button>

          <Button
            type="button"
            disabled={!hasAvatar || !isPhoneValid || !isEmailVerified || savingAll}
            onClick={handleSaveAndContinue}
            className="gap-1.5 order-1 sm:order-3"
          >
            {savingAll && <Loader2 className="h-4 w-4 animate-spin" />}
            {t("completeProfile.saveAndContinue", "Saqlash va davom etish")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

