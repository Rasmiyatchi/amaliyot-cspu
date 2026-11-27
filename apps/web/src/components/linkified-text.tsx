import { Fragment } from "react";

import { splitLinks } from "@/lib/linkify";

/**
 * Matnni ko'rsatadi, ichidagi http/https/www havolalarni bosiladigan link qiladi (yangi oynada,
 * `noopener noreferrer`). Matn React orqali chiqadi — HTML sifatida talqin qilinmaydi.
 * Butun qatori tugma bo'lgan joylarda (qo'ng'iroq ro'yxati) ishlatilmaydi — u yerda link
 * bosilishi qatorni ochish bilan to'qnashadi.
 */
export function LinkifiedText({ text }: { text: string }) {
  return (
    <>
      {splitLinks(text).map((part, i) =>
        part.type === "link" ? (
          <a
            key={i}
            href={part.href}
            target="_blank"
            rel="noopener noreferrer"
            className="break-all font-medium text-primary underline underline-offset-2 hover:opacity-80"
            onClick={(e) => e.stopPropagation()}
          >
            {part.value}
          </a>
        ) : (
          <Fragment key={i}>{part.value}</Fragment>
        ),
      )}
    </>
  );
}
