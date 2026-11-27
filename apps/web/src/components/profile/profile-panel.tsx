import { HTTPError } from "ky";
import { Camera, Eye, EyeOff, Loader2, Save } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  PASSWORD_MIN_LENGTH,
  useChangeMyPassword,
  useUpdateProfile,
  useUploadAvatar,
} from "@/lib/api/profile";
import { useAuthStore } from "@/stores/auth";

type PanelProps = {
  /** Forma shu qiymat `true` ga o'tganda joriy profil bilan qayta to'ldiriladi */
  active: boolean;
};

/** Profil: avatar, shaxsiy ma'lumotlar va parol — dialog va alohida sahifada bir xil. */
export function ProfilePanel({ active }: PanelProps) {
  const { t } = useTranslation();
  const user = useAuthStore((s) => s.user);
  const update = useUpdateProfile();
  const changePwd = useChangeMyPassword();
  const uploadAvatar = useUploadAvatar();

  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [middleName, setMiddleName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");

  const [currentPwd, setCurrentPwd] = useState("");
  const [newPwd, setNewPwd] = useState("");
  const [newPwd2, setNewPwd2] = useState("");
  const [showPwd, setShowPwd] = useState(false);
  const [previewAvatar, setPreviewAvatar] = useState<string | null>(null);
  const [imgError, setImgError] = useState(false);

  const fileRef = useRef<HTMLInputElement>(null);

  // Faqat dialog ochilganda formani to'ldiramiz. `user` o'zgarishiga (masalan, avatar
  // yuklangach) bog'lansa, saqlanmagan tahrirlar o'chib ketardi.
  useEffect(() => {
    if (!active) return;
    const u = useAuthStore.getState().user;
    if (!u) return;
    setFirstName(u.first_name);
    setLastName(u.last_name);
    setMiddleName(u.middle_name ?? "");
    setEmail(u.email ?? "");
    setPhone(u.phone ?? "");
    setCurrentPwd("");
    setNewPwd("");
    setNewPwd2("");
    setShowPwd(false);
  }, [active]);

  if (!user) return null;

  const isStudent = user.role === "student";
  const handleSaveProfile = async () => {
    try {
      if (isStudent) {
        await update.mutateAsync({
          email: email.trim() || null,
          phone: phone.trim() || null,
        });
      } else {
        if (!firstName.trim() || !lastName.trim()) {
          toast.error(t("profileDialog.nameRequired"));
          return;
        }
        await update.mutateAsync({
          first_name: firstName.trim(),
          last_name: lastName.trim(),
          middle_name: middleName.trim() || null,
          email: email.trim() || null,
          phone: phone.trim() || null,
        });
      }
      toast.success(t("profileDialog.profileUpdated"));
    } catch (e) {
      toast.error(e instanceof HTTPError ? e.message : t("common.error"));
    }
  };

  const handleChangePwd = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (changePwd.isPending) return;
    const data = new FormData(e.currentTarget);
    const currentPassword = String(data.get("current-password") ?? "");
    const newPassword = String(data.get("new-password") ?? "");
    const confirmedPassword = String(data.get("confirm-password") ?? "");
    if (newPassword.length < PASSWORD_MIN_LENGTH) {
      toast.error(t("profileDialog.pwdMinLength", { min: PASSWORD_MIN_LENGTH }));
      return;
    }
    if (newPassword !== confirmedPassword) {
      toast.error(t("profileDialog.pwdMismatch"));
      return;
    }
    if (newPassword === currentPassword) {
      toast.error(t("profileDialog.pwdSameAsCurrent"));
      return;
    }
    try {
      await changePwd.mutateAsync({
        current_password: currentPassword,
        new_password: newPassword,
      });
      toast.success(t("profileDialog.pwdChanged"));
      setCurrentPwd("");
      setNewPwd("");
      setNewPwd2("");
    } catch (e) {
      toast.error(e instanceof HTTPError ? e.message : t("common.error"));
    }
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
    setPreviewAvatar(localUrl);
    setImgError(false);

    try {
      await uploadAvatar.mutateAsync(file);
      toast.success(t("profileDialog.avatarUpdated"));
    } catch (e) {
      setPreviewAvatar(null);
      toast.error(e instanceof Error ? e.message : t("common.error"));
    }
  };

  const initials = (lastName[0] ?? "") + (firstName[0] ?? "");
  const togglePwdLabel = showPwd ? t("auth.login.hide") : t("auth.login.show");
  const avatarSrc = previewAvatar || user.avatar_url;

  return (
    <div className="space-y-4">
      {/* Avatar */}
      <div className="flex items-center gap-3 sm:gap-4 min-w-0">
        <button
          type="button"
          onClick={() => fileRef.current?.click()}
          className="group relative h-16 w-16 sm:h-20 sm:w-20 shrink-0 rounded-full focus:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          title={t("profileDialog.changeAvatar")}
          aria-label={t("profileDialog.changeAvatar")}
          disabled={uploadAvatar.isPending}
        >
          {avatarSrc && !imgError ? (
            <img
              src={avatarSrc}
              alt={t("profileDialog.avatarAlt")}
              onError={() => setImgError(true)}
              className="h-16 w-16 sm:h-20 sm:w-20 rounded-full object-cover"
            />
          ) : (
            <div className="flex h-16 w-16 sm:h-20 sm:w-20 items-center justify-center rounded-full bg-primary/10 text-xl sm:text-2xl font-semibold text-primary">
              {initials.toUpperCase()}
            </div>
          )}
          <div
            className={
              uploadAvatar.isPending
                ? "absolute inset-0 flex items-center justify-center rounded-full bg-black/40"
                : "absolute inset-0 flex items-center justify-center rounded-full bg-black/40 opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100"
            }
          >
            {uploadAvatar.isPending ? (
              <Loader2 className="h-4 w-4 sm:h-5 sm:w-5 animate-spin text-white" />
            ) : (
              <Camera className="h-4 w-4 sm:h-5 sm:w-5 text-white" />
            )}
          </div>
        </button>
        <input
          ref={fileRef}
          type="file"
          accept="image/jpeg,image/png,image/jpg,image/webp"
          className="hidden"
          onChange={(e) => {
            const input = e.currentTarget;
            void handleAvatarSelect(input.files?.[0] ?? null).finally(() => {
              // Xuddi shu rasmni qayta tanlash ham `change` chiqarsin
              input.value = "";
            });
          }}
        />
        <div className="flex-1 min-w-0">
          <div className="text-sm sm:text-base font-semibold truncate">{user.full_name}</div>
          <div className="truncate text-xs sm:text-sm text-muted-foreground">
            {user.email ?? t("profileDialog.noEmail")}
          </div>
        </div>
      </div>

      <Separator />

      <Tabs defaultValue="profile" className="w-full">
        <TabsList className="grid w-full grid-cols-2">
          <TabsTrigger value="profile" className="text-xs sm:text-sm">
            {t("profileDialog.tabs.profile")}
          </TabsTrigger>
          <TabsTrigger value="password" className="text-xs sm:text-sm">
            {t("profileDialog.tabs.password")}
          </TabsTrigger>
        </TabsList>

        <TabsContent value="profile" className="space-y-3 pt-2">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <Label htmlFor="prof-last" className="text-xs sm:text-sm">
                {t("profileDialog.lastName")} *
              </Label>
              <Input
                id="prof-last"
                value={lastName}
                onChange={(e) => setLastName(e.target.value)}
                disabled={isStudent}
                maxLength={100}
                className="mt-1 text-xs sm:text-sm"
              />
            </div>
            <div>
              <Label htmlFor="prof-first" className="text-xs sm:text-sm">
                {t("profileDialog.firstName")} *
              </Label>
              <Input
                id="prof-first"
                value={firstName}
                onChange={(e) => setFirstName(e.target.value)}
                disabled={isStudent}
                maxLength={100}
                className="mt-1 text-xs sm:text-sm"
              />
            </div>
            <div className="sm:col-span-2">
              <Label htmlFor="prof-middle" className="text-xs sm:text-sm">
                {t("profileDialog.middleName")}
              </Label>
              <Input
                id="prof-middle"
                value={middleName}
                onChange={(e) => setMiddleName(e.target.value)}
                disabled={isStudent}
                maxLength={100}
                className="mt-1 text-xs sm:text-sm"
              />
              {isStudent && (
                <p className="mt-1.5 text-xs text-muted-foreground">
                  {t("profileDialog.studentNameReadonlyHint")}
                </p>
              )}
            </div>
            <div>
              <div className="flex items-center justify-between">
                <Label htmlFor="prof-email" className="text-xs sm:text-sm">
                  {t("profileDialog.email")}
                </Label>
                {isStudent && user.email && (
                  user.is_email_verified && user.email === email ? (
                    <Badge variant="outline" className="text-[10px] py-0 border-emerald-500/30 text-emerald-600 bg-emerald-500/10">
                      {t("completeProfile.verified", "Tasdiqlangan")}
                    </Badge>
                  ) : (
                    <Badge variant="outline" className="text-[10px] py-0 border-amber-500/30 text-amber-600 bg-amber-500/10">
                      {t("completeProfile.notVerified", "Tasdiqlanmagan")}
                    </Badge>
                  )
                )}
              </div>
              <Input
                id="prof-email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="email"
                className="mt-1 text-xs sm:text-sm"
              />
            </div>
            <div>
              <Label htmlFor="prof-phone" className="text-xs sm:text-sm">
                {t("profileDialog.phone")}
              </Label>
              <Input
                id="prof-phone"
                type="tel"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+998 90 123 45 67"
                autoComplete="tel"
                maxLength={32}
                className="mt-1 text-xs sm:text-sm"
              />
            </div>
          </div>
          <div className="flex justify-end pt-2">
            <Button
              onClick={handleSaveProfile}
              disabled={update.isPending}
              className="w-full sm:w-auto"
            >
              {update.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
              <Save className="h-4 w-4" />
              {t("common.save")}
            </Button>
          </div>
        </TabsContent>

        <TabsContent value="password" className="space-y-3 pt-2">
          <form onSubmit={handleChangePwd} autoComplete="on" className="space-y-3">
            <input
              type="text"
              name="username"
              autoComplete="username"
              value={user.username}
              readOnly
              className="sr-only"
              tabIndex={-1}
              aria-label={t("auth.login.username")}
            />
            <Alert className="py-2.5 px-3">
              <AlertDescription className="text-xs">
                {t("profileDialog.pwdRules", { min: PASSWORD_MIN_LENGTH })}
              </AlertDescription>
            </Alert>
            <div className="space-y-3">
              <div>
                <Label htmlFor="cur-pwd" className="text-xs sm:text-sm">
                  {t("profileDialog.currentPwd")}
                </Label>
                <div className="relative mt-1">
                  <Input
                    id="cur-pwd"
                    name="current-password"
                    required
                    type={showPwd ? "text" : "password"}
                    value={currentPwd}
                    onChange={(e) => setCurrentPwd(e.target.value)}
                    autoComplete="current-password"
                    autoCapitalize="none"
                    autoCorrect="off"
                    spellCheck={false}
                    readOnly={changePwd.isPending}
                    className="pr-10 text-xs sm:text-sm"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPwd(!showPwd)}
                    aria-label={togglePwdLabel}
                    aria-pressed={showPwd}
                    title={togglePwdLabel}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  >
                    {showPwd ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </div>
              <div>
                <Label htmlFor="new-pwd" className="text-xs sm:text-sm">
                  {t("profileDialog.newPwd")}
                </Label>
                <Input
                  id="new-pwd"
                  name="new-password"
                  required
                  type={showPwd ? "text" : "password"}
                  value={newPwd}
                  onChange={(e) => setNewPwd(e.target.value)}
                  autoComplete="new-password"
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  readOnly={changePwd.isPending}
                  minLength={PASSWORD_MIN_LENGTH}
                  maxLength={128}
                  className="mt-1 text-xs sm:text-sm"
                />
              </div>
              <div>
                <Label htmlFor="new-pwd2" className="text-xs sm:text-sm">
                  {t("profileDialog.repeatPwd")}
                </Label>
                <Input
                  id="new-pwd2"
                  name="confirm-password"
                  required
                  type={showPwd ? "text" : "password"}
                  value={newPwd2}
                  onChange={(e) => setNewPwd2(e.target.value)}
                  autoComplete="new-password"
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  readOnly={changePwd.isPending}
                  minLength={PASSWORD_MIN_LENGTH}
                  maxLength={128}
                  className="mt-1 text-xs sm:text-sm"
                />
              </div>
            </div>
            <div className="flex justify-end pt-2">
              <Button type="submit" disabled={changePwd.isPending} className="w-full sm:w-auto">
                {changePwd.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
                {t("profileDialog.changePwdBtn")}
              </Button>
            </div>
          </form>
        </TabsContent>
      </Tabs>
    </div>
  );
}
