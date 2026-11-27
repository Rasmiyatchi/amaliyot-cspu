import { useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { SearchSelect } from "@/components/admin/assignments/search-select";
import { matchesSearch } from "@/components/admin/assignments/search-select-utils";
import type { FacetOption } from "@/lib/api/assignments";

/** Ro'yxatda bir vaqtda ko'rsatiladigan variantlar (qolgani — qidiruv orqali) */
const MAX_VISIBLE = 200;

type Props = {
  value: string;
  onValueChange: (id: string) => void;
  /** Joriy boshqa filtrlar bo'yicha haqiqiy biriktirishlardagi variantlar (facets) */
  options: readonly FacetOption[];
  loading?: boolean;
  /** Variant nomi (soni avtomatik qo'shiladi); berilmasa — `name` */
  getName?: (o: FacetOption) => string;
  placeholder: string;
  noneLabel: string;
  searchPlaceholder: string;
  emptyText: string;
  disabled?: boolean;
};

/**
 * O'zaro bog'liq filtr tanlovi: faqat joriy filtrlarga mos biriktirishlarda uchraydigan
 * variantlar, har birining yonida biriktirishlar soni. Qidiruv mijoz tomonida (apostrof farqsiz).
 */
export function FacetSelect({
  value,
  onValueChange,
  options,
  loading = false,
  getName = (o) => o.name,
  placeholder,
  noneLabel,
  searchPlaceholder,
  emptyText,
  disabled = false,
}: Props) {
  const { t } = useTranslation();
  const [search, setSearch] = useState("");
  // Ilgari ko'rilgan nomlar — tanlangan qiymat yangi kombinatsiyada uchramasa ham nomi ko'rinsin
  const knownNames = useRef(new Map<string, string>());
  for (const o of options) knownNames.current.set(o.id, getName(o));

  const filtered = useMemo(
    () => options.filter((o) => matchesSearch(getName(o), search)),
    [options, search, getName],
  );
  const visible = filtered.slice(0, MAX_VISIBLE);

  const label = (o: FacetOption) => `${getName(o)} (${o.count})`;
  const selected = options.find((o) => o.id === value);
  const known = knownNames.current.get(value);
  const selectedLabel = !value
    ? null
    : selected
      ? label(selected)
      : known
        ? `${known} (0)`
        : t("adminAssignments.facets.selectedNoMatch");

  return (
    <SearchSelect<FacetOption>
      value={value}
      onValueChange={(id) => onValueChange(id)}
      items={visible}
      getId={(o) => o.id}
      getLabel={label}
      selectedLabel={selectedLabel}
      search={search}
      onSearchChange={setSearch}
      loading={loading}
      placeholder={placeholder}
      searchPlaceholder={searchPlaceholder}
      emptyText={emptyText}
      noneLabel={noneLabel}
      clearable
      disabled={disabled}
      hint={
        filtered.length > visible.length
          ? t("assignmentsSearchSelect.moreResults", {
              shown: visible.length,
              total: filtered.length,
            })
          : null
      }
    />
  );
}
