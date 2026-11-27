import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";

type AvatarStudent = {
  first_name: string;
  last_name: string;
  full_name: string;
  avatar_url: string | null;
};

/** Eski (Windows'da saqlangan) yo'llarda teskari chiziq bo'lishi mumkin. */
function avatarSrc(url: string | null): string | null {
  const clean = url?.trim().replace(/\\/g, "/");
  return clean ? clean : null;
}

/**
 * Talabaning profil rasmi (admin "Talabalar", 2026-11-27). Rasm bo'lmasa yoki yuklanmasa —
 * initsiallar. `preview` — bosilganda katta ko'rinishda ochiladi (batafsil oynada).
 */
export function StudentAvatar({
  student,
  className,
  preview = false,
}: {
  student: AvatarStudent;
  className?: string;
  preview?: boolean;
}) {
  const { t } = useTranslation();
  const src = avatarSrc(student.avatar_url);
  // Rasm xatosi shu manzil uchun eslab qolinadi — boshqa talabaga o'tilsa qayta urinadi
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const showImage = !!src && failedSrc !== src;
  const initials = `${student.last_name?.[0] ?? ""}${student.first_name?.[0] ?? ""}`.toUpperCase();

  const circle = (
    <div
      className={cn(
        "flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-muted font-semibold text-muted-foreground",
        className,
      )}
    >
      {showImage ? (
        <img
          src={src}
          alt={student.full_name}
          loading="lazy"
          className="h-full w-full object-cover"
          onError={() => setFailedSrc(src)}
        />
      ) : (
        <span aria-hidden="true">{initials}</span>
      )}
    </div>
  );

  if (!preview || !showImage) return circle;
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="shrink-0 rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        title={t("studentsStudentDetailDialog.photoOpen")}
        aria-label={t("studentsStudentDetailDialog.photoOpen")}
      >
        {circle}
      </button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>{student.full_name}</DialogTitle>
            <DialogDescription>{t("studentsStudentDetailDialog.photoTitle")}</DialogDescription>
          </DialogHeader>
          <img
            src={src}
            alt={student.full_name}
            className="max-h-[70vh] w-full rounded-lg object-contain"
          />
        </DialogContent>
      </Dialog>
    </>
  );
}
