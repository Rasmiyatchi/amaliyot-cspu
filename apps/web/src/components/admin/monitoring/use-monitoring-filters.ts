import { useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import { useAcademicYears } from "@/lib/api/academic";
import {
  readMonitoringFilters,
  writeMonitoringFilters,
  type MonitoringFilters,
} from "@/lib/monitoring-filters";
import { useAuthStore } from "@/stores/auth";

export type MonitoringFiltersState = {
  filters: MonitoringFilters;
  setFilters: (patch: Partial<MonitoringFilters>) => void;
  /** Faol o'quv yili (yil tanlanmagan bo'lsa server shuni oladi) */
  activeYearId?: string;
  /** Fakultet admini — fakultet filtri qulflangan (server ham o'z fakultetini qo'llaydi) */
  facultyLocked: boolean;
  lockedFacultyId?: string;
};

/** URL'dagi monitoring filtrlari (TZ 2026-12-20 §2): yil, semestr, fakultet, amaliyot turi. */
export function useMonitoringFilters(): MonitoringFiltersState {
  const [searchParams, setSearchParams] = useSearchParams();
  const user = useAuthStore((s) => s.user);
  const facultyLocked = user?.role === "admin" && !!user.faculty_id;
  const years = useAcademicYears();
  const activeYearId = years.data?.find((y) => y.is_active)?.id;

  const filters = useMemo(() => {
    const f = readMonitoringFilters(searchParams);
    return facultyLocked ? { ...f, faculty: undefined } : f;
  }, [searchParams, facultyLocked]);

  const setFilters = (patch: Partial<MonitoringFilters>) =>
    setSearchParams((prev) => writeMonitoringFilters(prev, patch), { replace: true });

  return {
    filters,
    setFilters,
    activeYearId,
    facultyLocked,
    lockedFacultyId: facultyLocked ? (user?.faculty_id ?? undefined) : undefined,
  };
}

/** Admin modul ruxsati — `Protected` / backend `require_permission` bilan bir xil qoida. */
export function useAdminPermission(permission: string): boolean {
  const user = useAuthStore((s) => s.user);
  if (!user) return false;
  if (user.role === "super_admin") return true;
  const perms = user.permissions ?? [];
  return perms.includes(permission) || (permission === "contracts" && perms.includes("practice"));
}
