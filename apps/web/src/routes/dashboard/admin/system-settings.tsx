import {
  AlertTriangle,
  Bell,
  Clock,
  FileText,
  KeyRound,
  Loader2,
  Power,
  Save,
  Settings,
  Smartphone,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import {
  formatPracticeMinutes,
  MAX_PRACTICE_MINUTES,
  parsePracticeMinutes,
} from "@/components/attendance/practice-duration";
import { AttendanceControlCard } from "@/components/admin/attendance-control/attendance-control-card";
import { FinalReportDeadlineCard } from "@/components/admin/final-report-deadline/final-report-deadline-card";
import { GradingDeadlineCard } from "@/components/admin/grading-deadline/grading-deadline-card";
import { SeasonalDecorCard } from "@/components/admin/seasonal-decor/seasonal-decor-card";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import {
  useSystemSettings,
  useUpdateSystemSettings,
} from "@/lib/api/system-settings";
import { cn } from "@/lib/utils";
import { useAuthStore } from "@/stores/auth";

const MIN_FILE_MB = 1;
const MAX_FILE_MB = 500;

export function SystemSettingsPage() {
  const { t } = useTranslation();
  const me = useAuthStore((s) => s.user);
  const isSuperAdmin = me?.role === "super_admin";
  const { data, isPending, error } = useSystemSettings();
  const update = useUpdateSystemSettings();

  const [siteName, setSiteName] = useState("");
  const [siteDesc, setSiteDesc] = useState("");
  // Matn sifatida saqlanadi — maydonni tozalab yangi son yozish mumkin bo'lsin
  const [maxFileSize, setMaxFileSize] = useState("10");
  const [allowedTypes, setAllowedTypes] = useState("");
  const [emailNotif, setEmailNotif] = useState(true);
  const [maintenance, setMaintenance] = useState(false);
  const [maintenanceMsg, setMaintenanceMsg] = useState("");
  const [confirmMaintenance, setConfirmMaintenance] = useState<boolean | null>(null);
  // Kunlik majburiy amaliyot vaqti (soat + daqiqa maydonlari, matn sifatida)
  const [practiceHours, setPracticeHours] = useState("4");
  const [practiceMins, setPracticeMins] = useState("0");
  const [forceStudents, setForceStudents] = useState(false);
  const [forceSupervisors, setForceSupervisors] = useState(false);
  const [autoRebind, setAutoRebind] = useState(false);
  const [autoRebindIos, setAutoRebindIos] = useState(false);

  useEffect(() => {
    if (data) {
      setSiteName(data.site_name);
      setSiteDesc(data.site_description ?? "");
      setMaxFileSize(String(data.max_file_size_mb));
      setAllowedTypes(data.allowed_file_types.join(", "));
      setEmailNotif(data.email_notifications_enabled);
      setMaintenance(data.maintenance_mode);
      setMaintenanceMsg(data.maintenance_message ?? "");
      setPracticeHours(String(Math.floor(data.min_practice_minutes / 60)));
      setPracticeMins(String(data.min_practice_minutes % 60));
      setForceStudents(data.force_password_change_students);
      setForceSupervisors(data.force_password_change_supervisors);
      setAutoRebind(!!data.device_auto_rebind_enabled);
      setAutoRebindIos(!!data.device_auto_rebind_ios);
    }
  }, [data]);

  const practiceMinutes = parsePracticeMinutes(practiceHours, practiceMins);
  const practiceValid = practiceMinutes !== null;

  const maxSizeNumber = Number(maxFileSize);
  const maxSizeValid =
    Number.isInteger(maxSizeNumber) && maxSizeNumber >= MIN_FILE_MB && maxSizeNumber <= MAX_FILE_MB;

  const handleSave = async () => {
    if (!isSuperAdmin) return;
    if (!siteName.trim()) {
      toast.error(t("adminSystemSettings.siteNameRequired"));
      return;
    }
    if (!maxSizeValid) {
      toast.error(t("adminSystemSettings.maxSizeRange", { min: MIN_FILE_MB, max: MAX_FILE_MB }));
      return;
    }
    if (practiceMinutes === null) {
      toast.error(t("practiceHours.invalid", { max: MAX_PRACTICE_MINUTES / 60 }));
      return;
    }
    try {
      await update.mutateAsync({
        site_name: siteName.trim(),
        site_description: siteDesc.trim() || null,
        max_file_size_mb: maxSizeNumber,
        allowed_file_types: allowedTypes
          .split(",")
          .map((s) => s.trim().toLowerCase())
          .filter(Boolean),
        email_notifications_enabled: emailNotif,
        min_practice_minutes: practiceMinutes,
        force_password_change_students: forceStudents,
        force_password_change_supervisors: forceSupervisors,
        device_auto_rebind_enabled: autoRebind,
        device_auto_rebind_ios: autoRebindIos,
      });
      toast.success(t("adminSystemSettings.settingsSaved"));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("common.error"));
    }
  };

  const handleMaintenanceToggle = async () => {
    if (!isSuperAdmin || confirmMaintenance === null) return;
    try {
      await update.mutateAsync({
        maintenance_mode: confirmMaintenance,
        maintenance_message: confirmMaintenance ? maintenanceMsg.trim() || null : null,
      });
      toast.success(
        confirmMaintenance
          ? t("adminSystemSettings.maintenanceEnabled")
          : t("adminSystemSettings.maintenanceDisabled"),
      );
      setConfirmMaintenance(null);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("common.error"));
    }
  };

  if (!isSuperAdmin) {
    return (
      <div className="container py-8">
        <Alert variant="destructive">
          <AlertDescription>
            {t("adminSystemSettings.superAdminOnly")}
          </AlertDescription>
        </Alert>
      </div>
    );
  }

  return (
    <div className="container max-w-4xl py-8">
      <div className="mb-6 flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary/10">
          <Settings className="h-5 w-5 text-primary" />
        </div>
        <div>
          <h1 className="text-2xl font-semibold">{t("adminSystemSettings.title")}</h1>
          <p className="text-sm text-muted-foreground">
            {t("adminSystemSettings.subtitle")}
          </p>
        </div>
      </div>

      {isPending && (
        <div className="flex h-32 items-center justify-center">
          <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
        </div>
      )}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error.message}</AlertDescription>
        </Alert>
      )}

      {data && (
        <div className="space-y-6">
          {/* Maintenance — eng yuqorida, alohida card */}
          <Card className={maintenance ? "border-destructive/50" : ""}>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Power
                  className={
                    maintenance ? "h-4 w-4 text-destructive" : "h-4 w-4 text-success"
                  }
                />
                {t("adminSystemSettings.maintenanceTitle")}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {maintenance && (
                <Alert variant="destructive">
                  <AlertTriangle className="h-4 w-4" />
                  <AlertTitle>{t("adminSystemSettings.maintenanceAlertTitle")}</AlertTitle>
                  <AlertDescription>
                    {t("adminSystemSettings.maintenanceAlertDesc")}
                  </AlertDescription>
                </Alert>
              )}

              <div>
                <Label htmlFor="maint-msg">{t("adminSystemSettings.maintenanceMsgLabel")}</Label>
                <textarea
                  id="maint-msg"
                  value={maintenanceMsg}
                  onChange={(e) => setMaintenanceMsg(e.target.value)}
                  rows={2}
                  placeholder={t("adminSystemSettings.maintenanceMsgPlaceholder")}
                  className="mt-1 w-full rounded-md border border-input bg-transparent px-3 py-2 text-sm"
                />
              </div>

              <div className="flex justify-end">
                {maintenance ? (
                  <Button
                    variant="outline"
                    onClick={() => setConfirmMaintenance(false)}
                    disabled={update.isPending}
                  >
                    {update.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
                    {t("adminSystemSettings.disableMaintenance")}
                  </Button>
                ) : (
                  <Button
                    variant="destructive"
                    onClick={() => setConfirmMaintenance(true)}
                    disabled={update.isPending}
                  >
                    {update.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
                    <Power className="h-4 w-4" />
                    {t("adminSystemSettings.enableMaintenance")}
                  </Button>
                )}
              </div>
            </CardContent>
          </Card>

          {/* General settings */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Settings className="h-4 w-4" />
                {t("adminSystemSettings.generalTitle")}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div>
                <Label htmlFor="site-name">{t("adminSystemSettings.siteNameLabel")}</Label>
                <Input
                  id="site-name"
                  value={siteName}
                  onChange={(e) => setSiteName(e.target.value)}
                />
              </div>
              <div>
                <Label htmlFor="site-desc">{t("adminSystemSettings.siteDescLabel")}</Label>
                <textarea
                  id="site-desc"
                  value={siteDesc}
                  onChange={(e) => setSiteDesc(e.target.value)}
                  rows={2}
                  className="mt-1 w-full rounded-md border border-input bg-transparent px-3 py-2 text-sm"
                />
              </div>
            </CardContent>
          </Card>

          {/* Davomat: kunlik majburiy amaliyot vaqti */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Clock className="h-4 w-4" />
                {t("practiceHours.settingsTitle")}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <p className="text-sm text-muted-foreground">{t("practiceHours.settingsHint")}</p>
              <div className="grid max-w-sm grid-cols-2 gap-3">
                <div>
                  <Label htmlFor="practice-hours">{t("practiceHours.hoursLabel")}</Label>
                  <Input
                    id="practice-hours"
                    type="number"
                    inputMode="numeric"
                    min={0}
                    max={MAX_PRACTICE_MINUTES / 60}
                    step={1}
                    value={practiceHours}
                    onChange={(e) => setPracticeHours(e.target.value)}
                    aria-invalid={!practiceValid}
                  />
                </div>
                <div>
                  <Label htmlFor="practice-mins">{t("practiceHours.minutesLabel")}</Label>
                  <Input
                    id="practice-mins"
                    type="number"
                    inputMode="numeric"
                    min={0}
                    max={59}
                    step={5}
                    value={practiceMins}
                    onChange={(e) => setPracticeMins(e.target.value)}
                    aria-invalid={!practiceValid}
                  />
                </div>
              </div>
              {practiceValid ? (
                <p className="text-xs text-muted-foreground">
                  {t("practiceHours.preview", {
                    duration: formatPracticeMinutes(practiceMinutes, t),
                  })}
                </p>
              ) : (
                <p className="text-xs text-destructive">
                  {t("practiceHours.invalid", { max: MAX_PRACTICE_MINUTES / 60 })}
                </p>
              )}
            </CardContent>
          </Card>

          {/* Davomat nazorati (2026-11-26) — o'z saqlash tugmasi bilan */}
          <AttendanceControlCard settings={data} />

          {/* Yakuniy hisobot topshirish muddati (2026-12-20) — o'z saqlash tugmasi bilan */}
          <FinalReportDeadlineCard settings={data} />

          {/* Mavsumiy bezak (2026-12-24) — faqat ko'rinish, o'z saqlash tugmasi bilan */}
          <SeasonalDecorCard settings={data} canEdit={isSuperAdmin} />

          {/* Amaliyot rahbari baholash muddati (2026-12-23) — o'z saqlash tugmasi bilan */}
          <GradingDeadlineCard settings={data} />

          {/* Kirish: birinchi kirishda parolni majburiy almashtirish */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <KeyRound className="h-4 w-4" />
                {t("loginPolicy.title")}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <p className="text-sm text-muted-foreground">{t("loginPolicy.hint")}</p>
              <label className="flex cursor-pointer items-start gap-3">
                <input
                  type="checkbox"
                  checked={forceStudents}
                  onChange={(e) => setForceStudents(e.target.checked)}
                  className="mt-0.5 h-4 w-4"
                />
                <div>
                  <div className="text-sm font-medium">{t("loginPolicy.students")}</div>
                  <div className="text-xs text-muted-foreground">{t("loginPolicy.studentsHint")}</div>
                </div>
              </label>
              <label className="flex cursor-pointer items-start gap-3">
                <input
                  type="checkbox"
                  checked={forceSupervisors}
                  onChange={(e) => setForceSupervisors(e.target.checked)}
                  className="mt-0.5 h-4 w-4"
                />
                <div>
                  <div className="text-sm font-medium">{t("loginPolicy.supervisors")}</div>
                  <div className="text-xs text-muted-foreground">{t("loginPolicy.supervisorsHint")}</div>
                </div>
              </label>
              <p className="text-xs text-muted-foreground">{t("loginPolicy.adminsNote")}</p>
            </CardContent>
          </Card>

          {/* Qurilma: xuddi shu telefon tanilsa avtomatik qayta bog'lash (2026-12-10) */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Smartphone className="h-4 w-4" />
                {t("deviceRebind.title")}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <p className="text-sm text-muted-foreground">{t("deviceRebind.hint")}</p>
              <label className="flex cursor-pointer items-start gap-3">
                <input
                  type="checkbox"
                  checked={autoRebind}
                  onChange={(e) => setAutoRebind(e.target.checked)}
                  className="mt-0.5 h-4 w-4"
                />
                <div>
                  <div className="text-sm font-medium">{t("deviceRebind.enabled")}</div>
                  <div className="text-xs text-muted-foreground">{t("deviceRebind.enabledHint")}</div>
                </div>
              </label>
              <label
                className={cn(
                  "flex items-start gap-3",
                  autoRebind ? "cursor-pointer" : "cursor-not-allowed opacity-60",
                )}
              >
                <input
                  type="checkbox"
                  checked={autoRebindIos}
                  disabled={!autoRebind}
                  onChange={(e) => setAutoRebindIos(e.target.checked)}
                  className="mt-0.5 h-4 w-4"
                />
                <div>
                  <div className="text-sm font-medium">{t("deviceRebind.ios")}</div>
                  <div className="text-xs text-muted-foreground">{t("deviceRebind.iosHint")}</div>
                </div>
              </label>
            </CardContent>
          </Card>

          {/* File upload */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <FileText className="h-4 w-4" />
                {t("adminSystemSettings.fileLimitsTitle")}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <Label htmlFor="max-size">{t("adminSystemSettings.maxSizeLabel")}</Label>
                  <Input
                    id="max-size"
                    type="number"
                    inputMode="numeric"
                    min={MIN_FILE_MB}
                    max={MAX_FILE_MB}
                    step={1}
                    value={maxFileSize}
                    onChange={(e) => setMaxFileSize(e.target.value)}
                    aria-invalid={!maxSizeValid}
                  />
                  {!maxSizeValid && (
                    <p className="mt-1 text-xs text-destructive">
                      {t("adminSystemSettings.maxSizeRange", { min: MIN_FILE_MB, max: MAX_FILE_MB })}
                    </p>
                  )}
                </div>
                <div>
                  <Label htmlFor="allowed-types">
                    {t("adminSystemSettings.allowedTypesLabel")}
                  </Label>
                  <Input
                    id="allowed-types"
                    value={allowedTypes}
                    onChange={(e) => setAllowedTypes(e.target.value)}
                    placeholder={t("adminSystemSettings.allowedTypesPlaceholder")}
                  />
                </div>
              </div>
            </CardContent>
          </Card>

          {/* Notifications */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Bell className="h-4 w-4" />
                {t("adminSystemSettings.notificationsTitle")}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <label className="flex cursor-pointer items-center gap-3">
                <input
                  type="checkbox"
                  checked={emailNotif}
                  onChange={(e) => setEmailNotif(e.target.checked)}
                  className="h-4 w-4"
                />
                <div>
                  <div className="text-sm font-medium">{t("adminSystemSettings.emailNotifLabel")}</div>
                  <div className="text-xs text-muted-foreground">
                    {t("adminSystemSettings.emailNotifHint")}
                  </div>
                </div>
              </label>
            </CardContent>
          </Card>

          <Separator />

          <div className="flex justify-end">
            <Button onClick={handleSave} disabled={update.isPending || !maxSizeValid || !practiceValid}>
              {update.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
              <Save className="h-4 w-4" />
              {t("adminSystemSettings.saveButton")}
            </Button>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={confirmMaintenance !== null}
        title={
          confirmMaintenance
            ? t("adminSystemSettings.confirmEnableTitle")
            : t("adminSystemSettings.confirmDisableTitle")
        }
        description={
          confirmMaintenance
            ? t("adminSystemSettings.confirmEnableDesc")
            : t("adminSystemSettings.confirmDisableDesc")
        }
        variant={confirmMaintenance ? "destructive" : "default"}
        confirmText={
          confirmMaintenance
            ? t("adminSystemSettings.enableShort")
            : t("adminSystemSettings.disableShort")
        }
        isPending={update.isPending}
        onConfirm={handleMaintenanceToggle}
        onClose={() => setConfirmMaintenance(null)}
      />
    </div>
  );
}
