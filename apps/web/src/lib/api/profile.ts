import { useMutation } from "@tanstack/react-query";

import i18n from "@/i18n";
import { api } from "@/lib/api";
import { uploadFile, useUploadLimit } from "@/lib/upload";
import { useAuthStore, type User } from "@/stores/auth";

export type ProfileUpdate = {
  first_name?: string;
  last_name?: string;
  middle_name?: string | null;
  email?: string | null;
  phone?: string | null;
};

export type ChangePassword = {
  current_password: string;
  new_password: string;
};

/** Parol siyosati — backend `ChangePasswordRequest` / `ForceChangePasswordRequest` bilan bir xil. */
export const PASSWORD_MIN_LENGTH = 6;

export function useUpdateProfile() {
  const setUser = useAuthStore((s) => s.setUser);
  return useMutation({
    mutationFn: (data: ProfileUpdate) =>
      api.patch("v1/auth/me", { json: data }).json<User>(),
    onSuccess: (user) => setUser(user),
  });
}

export function useChangeMyPassword() {
  return useMutation({
    mutationFn: (data: ChangePassword) =>
      api.post("v1/auth/me/change-password", { json: data }),
  });
}

/** Avatar yuklash — multipart (`lib/upload.ts`: hajm chegarasi, uzilsa qayta urinish). */
export function useUploadAvatar() {
  const setUser = useAuthStore((s) => s.setUser);
  const maxBytes = useUploadLimit();
  return useMutation({
    mutationFn: (file: File) =>
      uploadFile<User>({
        url: "/api/v1/auth/me/avatar",
        file,
        maxBytes,
        fallbackError: i18n.t("common.avatarUploadFailed"),
      }),
    onSuccess: (user) => setUser(user),
  });
}

export async function sendEmailVerificationCode(
  email: string
): Promise<{ message: string; expires_in: number }> {
  return api.post("v1/auth/email/send-code", { json: { email } }).json();
}

export async function verifyEmailCode(
  email: string,
  code: string
): Promise<User> {
  return api.post("v1/auth/email/verify-code", { json: { email, code } }).json();
}

export async function forgotPassword(
  username: string
): Promise<{ message: string; masked_email: string }> {
  return api.post("v1/auth/forgot-password", { json: { username } }).json();
}

export function useSendEmailCode() {
  return useMutation({
    mutationFn: (email: string) => sendEmailVerificationCode(email),
  });
}

export function useVerifyEmailCode() {
  const setUser = useAuthStore((s) => s.setUser);
  return useMutation({
    mutationFn: async ({ email, code }: { email: string; code: string }) => {
      const user = await verifyEmailCode(email, code);
      setUser(user);
      return user;
    },
  });
}
