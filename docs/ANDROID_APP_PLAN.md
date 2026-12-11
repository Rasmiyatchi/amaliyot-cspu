# Android ilova — soxta GPS'ga qarshi davomat (texnik reja)

> Holat: 2026-12-10, **faqat reja** (kod yozilmagan). Manba: `TZ_qurilma_va_gps.md`, 2.2(a) va 5-bo'lim.
> Bog'liq ish: A bosqichi (`dvc` cookie, telefon-only bog'lash) va B bosqichi (talabaga koordinata
> berilmaydi; hududdan tashqari xabarida masofa ataylab qoldirilgan) — bajarilgan.

## 1. Muammo va nega ilova kerak

Android'da "Developer options → Select mock location app" orqali istalgan ilova (Fake GPS va h.k.)
butun tizim uchun joylashuvni almashtira oladi. Brauzerdagi `navigator.geolocation` bu soxta
nuqtani oddiy joylashuvdek oladi. **Veb-sayt mock'ni aniqlay olmaydi** — bunday API yo'q.

Native Android kodi esa ikkita narsani biladi:

| Qatlam | Nimani ushlaydi | Nimani ushlamaydi |
|---|---|---|
| `Location.isMock()` (API 31+) / `isFromMockProvider()` (API 18–30) | Developer options'dagi mock ilovalar (eng keng tarqalgan usul) | Root + LSPosed/Xposed modullari (`isMock`ni soxtalaydi) |
| Play Integrity API | Root, o'zgartirilgan ilova (APK qayta yig'ilgan), emulyator, Play'dan o'rnatilmagan nusxa | Root'siz mock ilova (buni 1-qatlam ushlaydi) |

Ikkalasi birga ishlatiladi: 1-qatlam oddiy fake GPS'ni, 2-qatlam 1-qatlamni chetlab o'tishga
urinishni yopadi. iOS va veb hozircha avvalgidek qoladi (iOS'da tizim darajasidagi mock ancha qiyin).

## 2. Arxitektura

### 2.1. `apps/mobile` — Capacitor qobig'i

- Capacitor (joriy major versiya) bilan mavjud `apps/web` build'i (`dist/`) o'raladi; alohida
  `apps/mobile` paketi: `capacitor.config.ts`, `android/` loyiha, pnpm workspace'ga qo'shiladi.
- **Faqat talaba rejimi.** Ilova ichida login'dan keyin `role !== "student"` bo'lsa — "Bu ilova
  faqat talabalar uchun, saytdan foydalaning" ekrani. Admin/supervizor sahifalari ilovaga
  kiritilmaydi (bundle'ni kichraytirish uchun alohida Vite entry yoki route guard).
- API manzili: ilova `https://<domen>/api` ga to'g'ridan-to'g'ri murojaat qiladi
  (`server.hostname` + `androidScheme: "https"`, cookie'lar ishlashi uchun bir xil sayt).
- Ilova kodi veb bilan bir xil; native qism faqat kichik plagin (2.2) va Play Integrity
  chaqiruvi. Frontend `Capacitor.isNativePlatform()` bo'yicha check-in'ni plagin orqali yuboradi.

### 2.2. Native plagin: `MockSafeLocation` (Kotlin)

Standart `@capacitor/geolocation` mock belgisini qaytarmaydi, shuning uchun o'zimizning plagin:

```text
getPosition({ timeoutMs, minAccuracyM }) →
  { lat, lng, accuracy, timestamp, mock: boolean, provider }
```

- `FusedLocationProviderClient.getCurrentLocation(PRIORITY_HIGH_ACCURACY)`.
- `mock = if (SDK_INT >= 31) location.isMock else location.isFromMockProvider`.
- Qo'shimcha (ixtiyoriy) belgi: `Settings.Secure.ALLOW_MOCK_LOCATION` (eski Android) — faqat log uchun.
- **`mock == true` bo'lsa:** oddiy check-in yuborilmaydi. Ilova serverga
  `POST /attendance/assignments/{id}/check-in` ni `mock: true` belgisi bilan yuboradi (koordinatasiz),
  server uni **rad etadi** (403, "Soxta joylashuv ilovasi aniqlandi — uni o'chiring") va
  `loguru` + audit (`attendance_mock_detected`) ga yozadi; takrorlansa adminlarga xabar (15 daqiqalik
  cooldown — `device_blocked` dagi kabi). Talabaga: "Developer options → mock location app"ni o'chirish
  bo'yicha ko'rsatma.

### 2.3. Play Integrity API (check-in/out oldidan)

Oqim (classic request, nonce bilan — davomat kuniga 2 marta, kechikish muhim emas):

```text
1. Ilova → POST /api/v1/attendance/integrity-nonce {assignment_id, kind: in|out}
   Server: nonce = token_urlsafe(32); Redis'da `pi:nonce:<nonce>` = {user_id, assignment_id, kind},
   TTL 5 daqiqa, bir martalik (GETDEL). Javob: {nonce}
2. Ilova → IntegrityManager.requestIntegrityToken(nonce, cloudProjectNumber) → integrity_token
3. Ilova → POST .../check-in {lat, lng, accuracy_m, device_id, mock: false, integrity_token}
4. Server → Google: POST https://playintegrity.googleapis.com/v1/<package>:decodeIntegrityToken
   (service account, scope .../auth/playintegrity) → verdict JSON
5. Server tekshiradi (hammasi shart):
   - requestDetails.nonce == Redis'dagi nonce (va u shu user/assignment/kind uchun, ishlatilmagan)
   - requestDetails.requestPackageName == bizning paket nomi
   - requestDetails.timestampMillis — 5 daqiqadan eski emas
   - appIntegrity.appRecognitionVerdict == "PLAY_RECOGNIZED"
   - "MEETS_DEVICE_INTEGRITY" ∈ deviceIntegrity.deviceRecognitionVerdict
   O'tmasa → 403 (umumiy matn) + log; o'tsa → hozirgi geo-fence tekshiruvi davom etadi.
```

- Kelajakda kechikishni kamaytirish kerak bo'lsa — "standard request" (oldindan tayyorlangan token
  provider + `requestHash` = so'rov parametrlarining SHA-256 xeshi) ga o'tish mumkin.
- Verdikt (qisqartirilgan) muvaffaqiyatli `attendance_events` ga JSONB ustun sifatida yozilishi
  mumkin (`integrity_verdict`) — nizoli holatlarni tahlil qilish uchun.

### 2.4. Server: rejim va qurilma bog'lash bilan moslik

- Yangi sozlama: `system_settings.android_integrity_required BOOLEAN NOT NULL DEFAULT false`
  (admin sozlamalar sahifasida, mavjud "Qurilma" kartasi yonida). **Boshida o'chiq.**
- Yoqilganda: talabaning bog'langan qurilmasi `device_info.platform == "Android"` bo'lsa,
  check-in/out **faqat** yaroqli `integrity_token` bilan qabul qilinadi (ya'ni brauzerdan emas,
  ilovadan). iOS va kompyuter (admin ruxsati bilan) — avvalgidek veb orqali.
- Istisno: `students.integrity_exempt BOOLEAN DEFAULT false` — Google Play xizmatlari yo'q
  telefonlar (2019+ Huawei/Honor HMS) uchun admin ruxsati, audit bilan. Bu ro'yxatni
  "Qurilmalar" sahifasida filtr bilan ko'rsatish.
- **WebView va A4 qoidasi:** Capacitor WebView User-Agent'ida `; wv` bor — hozirgi A4 qoidasi uni
  "ilova ichidagi brauzer" deb rad etadi. Ilova so'rovlari uchun istisno faqat **yaroqli integrity
  token** bilan beriladi (UA yoki maxsus header soxtalashtiriladi): login'da ham nonce + token
  (`purpose: login`), check-in'da — yuqoridagi oqim.
- **Cookie jar:** ilova WebView'i Chrome'dan alohida cookie va localStorage'ga ega → birinchi
  ilova login'i "boshqa qurilma" bo'ladi. Yechim: integrity tekshiruvidan o'tgan login'da, agar
  bog'langan qurilma ham Android bo'lsa, **bir martalik** brauzer → ilova qayta bog'lash
  (`device_rebind_app` audit, 30 kunda 1 marta). Muqobil — joriy qilish kuni Android talabalari
  qurilmalarini ommaviy uzish ("Qurilmalar" sahifasidagi mavjud funksiya).
- Konfiguratsiya (`.env`): `PLAY_INTEGRITY_PACKAGE`, `PLAY_INTEGRITY_SA_JSON` (fayl yo'li, git'ga
  tushmaydi), `PLAY_INTEGRITY_CLOUD_PROJECT_NUMBER` (ilovaga build vaqtida).
- Bog'liqlik: `google-auth` (service account access token) + mavjud `httpx`.

## 3. Zarur narsalar (tashkiliy)

- **Google Play Console** dasturchi hisobi (bir martalik to'lov). Universitet nomidan
  *tashkilot* hisobi tavsiya etiladi — D-U-N-S raqami kerak bo'ladi. Shaxsiy yangi hisoblar uchun
  Google production'dan oldin yopiq testni (bir necha o'n testerni 14 kun) talab qiladi — joriy
  qoidani hisob ochishda tekshiring.
- **Ilovani imzolash:** Play App Signing (asosiy kalitni Google saqlaydi) + bizning *upload key*
  (keystore). Keystore va paroli seyfda, zaxira nusxasi bilan — yo'qolsa yangilash murakkablashadi.
- **Google Cloud loyihasi:** Play Integrity API yoqiladi, Play Console'da ilovaga bog'lanadi;
  server uchun service account (JSON kalit faqat serverda).
- **Kvota:** Play Integrity'ning standart kunlik kvotasi cheklangan (taxminan 10 000 so'rov/kun).
  Talabalar soni × 2 (kelish + ketish) bundan oshsa — Play Console orqali oshirishni oldindan so'rash.
- Maxfiylik siyosati sahifasi (joylashuv ruxsati uchun Play talab qiladi) va Data safety formasi.

## 4. Bosqichlar va taxminiy hajm

| # | Bosqich | Taxminiy hajm |
|---|---|---|
| 1 | `apps/mobile`: Capacitor qobig'i, talaba rejimi, Android build (debug/release), CI'da APK/AAB | 2–3 kun |
| 2 | `MockSafeLocation` plagini (Kotlin) + frontend integratsiya + `mock: true` rad etish oqimi | 2 kun |
| 3 | Server: nonce endpoint (Redis), `decodeIntegrityToken`, verdikt tekshiruvi, sozlama + `integrity_exempt`, migratsiya, testlar | 3–4 kun |
| 4 | Qurilma bog'lash bilan moslik: ilova login'i, WebView istisnosi, bir martalik brauzer → ilova o'tishi | 2 kun |
| 5 | Play Console: hisob, listing, maxfiylik siyosati, ichki/yopiq test, ko'rib chiqish | 1–3 hafta (kalendar) |
| 6 | Pilot: bitta fakultet, `android_integrity_required` faqat ularga (yoki umumiy, istisnolar bilan), keyin hammaga | 1–2 hafta |

Jami dasturlash: **~2–2,5 hafta**; Play'ga chiqarish va pilot bilan birga — **~1–1,5 oy**.

## 5. Xavflar

- **Google Play xizmatlarisiz telefonlar** (yangi Huawei/Honor) — Play Integrity ishlamaydi →
  `integrity_exempt` admin ro'yxati shart; aks holda bu talabalar davomat qila olmaydi.
- **Root + maxsus modullar** Play Integrity'ning `MEETS_DEVICE_INTEGRITY`ini ham chetlab o'tishga
  urinadi (Play'ning "strong" verdiktigacha) — mutlaq himoya yo'q, maqsad: narxni keskin oshirish.
- Ilovani o'rnatmagan Android talabasi rejim yoqilgach davomat qila olmaydi — joriy qilishdan
  1–2 hafta oldin e'lon va saytda "Ilovani o'rnating" banneri.
- Eski Android (API 23 dan past) — Capacitor/Play Integrity talablariga qarab qo'llab-quvvatlanmaydi;
  pilotda bunday qurilmalar sonini `device_info.platform_version` bo'yicha oldindan hisoblash.
