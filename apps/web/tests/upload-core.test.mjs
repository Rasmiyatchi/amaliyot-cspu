import assert from "node:assert/strict";
import { test } from "node:test";

const {
  UploadNetworkError,
  abortableSleep,
  exceedsLimit,
  formatFileSize,
  isAbortError,
  isRetryableUploadError,
  runWithRetry,
  sendWithXhr,
  uploadPercent,
} = await import("../src/lib/upload-core.ts");

const MB = 1024 * 1024;

/** Brauzerdagi XMLHttpRequest o'rnida: testdan boshqariladi. */
class FakeXhr {
  constructor() {
    this.upload = { onprogress: null, onload: null };
    this.onload = null;
    this.onerror = null;
    this.onabort = null;
    this.status = 0;
    this.statusText = "";
    this.responseText = "";
    this.withCredentials = false;
    this.headers = {};
    this.responseHeaders = "";
    this.aborted = false;
    this.sentBody = undefined;
  }
  open(method, url) {
    this.method = method;
    this.url = url;
  }
  setRequestHeader(name, value) {
    this.headers[name] = value;
  }
  send(body) {
    this.sentBody = body;
  }
  abort() {
    this.aborted = true;
    this.onabort?.();
  }
  getAllResponseHeaders() {
    return this.responseHeaders;
  }
  // ─── test yordamchilari ───
  progress(loaded, total) {
    this.upload.onprogress?.({ loaded, total, lengthComputable: true });
  }
  uploaded() {
    this.upload.onload?.();
  }
  respond(status, body = "", headers = "content-type: application/json\r\n") {
    this.status = status;
    this.statusText = status === 200 ? "OK" : "";
    this.responseText = body;
    this.responseHeaders = headers;
    this.onload?.();
  }
  fail() {
    this.onerror?.();
  }
}

function start(init = {}, hooks = {}) {
  const xhr = new FakeXhr();
  const promise = sendWithXhr("/api/v1/files", { method: "POST", ...init }, {
    ...hooks,
    createXhr: () => xhr,
  });
  return { xhr, promise };
}

test("fayl hajmi o'qiladigan ko'rinishda", () => {
  assert.equal(formatFileSize(500), "1 KB");
  assert.equal(formatFileSize(850 * 1024), "850 KB");
  assert.equal(formatFileSize(9.6 * MB), "9.6 MB");
  assert.equal(formatFileSize(18 * MB), "18 MB");
  assert.equal(formatFileSize(27.4 * MB), "27 MB");
});

test("foiz 0–100 oralig'ida, jami 0 bo'lsa 0", () => {
  assert.equal(uploadPercent(0, 0), 0);
  assert.equal(uploadPercent(5, 10), 50);
  assert.equal(uploadPercent(12, 10), 100);
  assert.equal(uploadPercent(-1, 10), 0);
});

test("chegara: noma'lum yoki 0 bo'lsa tekshirilmaydi", () => {
  assert.equal(exceedsLimit(27 * MB, 20 * MB), true);
  assert.equal(exceedsLimit(20 * MB, 20 * MB), false);
  assert.equal(exceedsLimit(27 * MB, null), false);
  assert.equal(exceedsLimit(27 * MB, undefined), false);
  assert.equal(exceedsLimit(27 * MB, 0), false);
});

test("XHR: progress, sarlavhalar va muvaffaqiyatli javob Response bo'lib qaytadi", async () => {
  const seen = [];
  let sentCalled = false;
  const body = new FormData();
  const { xhr, promise } = start(
    { body, credentials: "include", headers: { Authorization: "Bearer x" } },
    { onUploadProgress: (l, t) => seen.push([l, t]), onUploadSent: () => (sentCalled = true) },
  );
  assert.equal(xhr.method, "POST");
  assert.equal(xhr.url, "/api/v1/files");
  assert.equal(xhr.withCredentials, true);
  assert.equal(xhr.headers.authorization, "Bearer x");
  assert.equal(xhr.sentBody, body);

  xhr.progress(5, 10);
  xhr.progress(10, 10);
  xhr.uploaded();
  xhr.respond(200, '{"id":7}');

  const res = await promise;
  assert.deepEqual(seen, [
    [5, 10],
    [10, 10],
  ]);
  assert.equal(sentCalled, true);
  assert.equal(res.status, 200);
  assert.equal(res.ok, true);
  assert.equal(res.headers.get("content-type"), "application/json");
  assert.deepEqual(await res.json(), { id: 7 });
});

test("XHR: server xatosi (413) ham Response — xabarni yuqori qatlam o'qiydi", async () => {
  const { xhr, promise } = start();
  xhr.respond(413, "<html>413</html>", "content-type: text/html\r\n");
  const res = await promise;
  assert.equal(res.status, 413);
  assert.equal(res.ok, false);
});

test("XHR: fayl yuborilmasdan aloqa uzilsa — sent=false (qayta urinsa bo'ladi)", async () => {
  const { xhr, promise } = start();
  xhr.progress(3, 10);
  xhr.fail();
  await assert.rejects(promise, (e) => {
    assert.ok(e instanceof UploadNetworkError);
    assert.equal(e.sent, false);
    assert.equal(e.stalled, false);
    assert.equal(isRetryableUploadError(e), true);
    return true;
  });
});

test("XHR: fayl yuborilgach javob kelmasa — sent=true (qayta yuborilmaydi)", async () => {
  const { xhr, promise } = start();
  xhr.uploaded();
  xhr.fail();
  await assert.rejects(promise, (e) => {
    assert.ok(e instanceof UploadNetworkError);
    assert.equal(e.sent, true);
    assert.equal(isRetryableUploadError(e), false);
    return true;
  });
});

test("XHR: status 0 bilan onload — tarmoq xatosi deb hisoblanadi", async () => {
  const { xhr, promise } = start();
  xhr.respond(0);
  await assert.rejects(promise, (e) => e instanceof UploadNetworkError && e.sent === true);
});

test("XHR: uzoq vaqt siljimasa (stall) — to'xtatiladi va sent=false", async () => {
  const { xhr, promise } = start({}, { stallMs: 20 });
  xhr.progress(1, 10);
  await assert.rejects(promise, (e) => {
    assert.ok(e instanceof UploadNetworkError);
    assert.equal(e.stalled, true);
    assert.equal(e.sent, false);
    return true;
  });
  assert.equal(xhr.aborted, true);
});

test("XHR: progress kelib tursa stall taymeri qayta boshlanadi", async () => {
  const { xhr, promise } = start({}, { stallMs: 40 });
  for (let i = 1; i <= 4; i++) {
    await new Promise((r) => setTimeout(r, 15));
    xhr.progress(i, 10);
  }
  xhr.uploaded();
  xhr.respond(201, "{}");
  const res = await promise;
  assert.equal(res.status, 201);
});

test("XHR: javob kutish chegarasi (responseMs) — stalled va sent=true", async () => {
  const { xhr, promise } = start({}, { stallMs: 1000, responseMs: 20 });
  xhr.uploaded();
  await assert.rejects(promise, (e) => e instanceof UploadNetworkError && e.sent && e.stalled);
});

test("XHR: «Bekor qilish» — AbortError, so'rov to'xtatiladi", async () => {
  const controller = new AbortController();
  const { xhr, promise } = start({ signal: controller.signal });
  xhr.progress(2, 10);
  controller.abort();
  await assert.rejects(promise, (e) => isAbortError(e));
  assert.equal(xhr.aborted, true);
});

test("XHR: oldindan bekor qilingan signal — so'rov ochilmaydi", async () => {
  const controller = new AbortController();
  controller.abort();
  const { xhr, promise } = start({ signal: controller.signal });
  await assert.rejects(promise, (e) => isAbortError(e));
  assert.equal(xhr.method, undefined);
});

const noSleep = async () => {};

test("qayta urinish: aloqa uzilsa 2 marta qayta yuboriladi va muvaffaqiyat qaytadi", async () => {
  const attempts = [];
  const retries = [];
  const result = await runWithRetry(
    async (attempt) => {
      attempts.push(attempt);
      if (attempt < 3) throw new UploadNetworkError(false, false);
      return "ok";
    },
    { sleep: noSleep, onRetry: (next, max) => retries.push([next, max]) },
  );
  assert.equal(result, "ok");
  assert.deepEqual(attempts, [1, 2, 3]);
  assert.deepEqual(retries, [
    [2, 3],
    [3, 3],
  ]);
});

test("qayta urinish: urinishlar tugasa oxirgi xato qaytadi", async () => {
  let calls = 0;
  await assert.rejects(
    runWithRetry(
      async () => {
        calls++;
        throw new UploadNetworkError(false, true);
      },
      { retries: 2, sleep: noSleep },
    ),
    (e) => e instanceof UploadNetworkError && e.stalled,
  );
  assert.equal(calls, 3);
});

test("qayta urinish: fayl yetib borgan bo'lsa (sent) yoki boshqa xato — qayta yuborilmaydi", async () => {
  let calls = 0;
  await assert.rejects(
    runWithRetry(
      async () => {
        calls++;
        throw new UploadNetworkError(true, false);
      },
      { sleep: noSleep },
    ),
  );
  assert.equal(calls, 1);

  calls = 0;
  await assert.rejects(
    runWithRetry(
      async () => {
        calls++;
        throw new Error("400");
      },
      { sleep: noSleep },
    ),
    /400/,
  );
  assert.equal(calls, 1);
});

test("qayta urinish: kutish paytida bekor qilinsa — AbortError, yangi urinish yo'q", async () => {
  const controller = new AbortController();
  let calls = 0;
  const promise = runWithRetry(
    async () => {
      calls++;
      throw new UploadNetworkError(false, false);
    },
    { signal: controller.signal, delaysMs: [10_000] },
  );
  setTimeout(() => controller.abort(), 10);
  await assert.rejects(promise, (e) => isAbortError(e));
  assert.equal(calls, 1);
});

test("qayta urinish: kutish vaqtlari ketma-ket olinadi", async () => {
  const waits = [];
  await assert.rejects(
    runWithRetry(
      async () => {
        throw new UploadNetworkError(false, false);
      },
      { retries: 3, delaysMs: [2000, 5000], sleep: async (ms) => void waits.push(ms) },
    ),
  );
  assert.deepEqual(waits, [2000, 5000, 5000]);
});

test("abortableSleep: bekor qilingan signal darhol rad etadi", async () => {
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(abortableSleep(1000, controller.signal), (e) => isAbortError(e));
  await abortableSleep(1);
});
