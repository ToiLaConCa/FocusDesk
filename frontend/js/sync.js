/**
 * FocusDeckSync - Engine đồng bộ 2 chiều (Milestone M7 - Task F9 & CONTRACT C9)
 * 
 * Luồng hoạt động:
 * 1. Push: Đẩy các sự kiện ngoại tuyến đang chờ (answer, mood, note_upsert, note_delete)
 * 2. Pull: Kéo delta changes từ cursor hiện tại (phân trang limit=500 & has_more)
 * 3. Upload: Đẩy các file đang chờ trong upload_queue
 * 4. Job status: Cập nhật trạng thái các jobs upload/prefetch dở dang
 * 5. Prefetch: Kích hoạt sinh trước nội dung nếu còn quota ngày
 * 6. Non-blocking & Backoff: Thử lại với backoff khi mất mạng, không chặn thao tác người dùng.
 */

(function (window) {
  "use strict";

  const DEFAULT_BACKOFF_MS = 2000;
  const MAX_BACKOFF_MS = 60000;

  const FocusDeckSync = {
    isSyncing: false,
    _syncPromise: null,
    _run: null,
    lastSyncTime: null,
    backoffMs: DEFAULT_BACKOFF_MS,
    retryTimer: null,
    status: "idle", // "idle" | "syncing" | "offline"
    // Every request of a sync has a time limit: one without a reply would hold the answers that wait for the next sync.
    requestTimeoutMs: 60000,

    /**
     * Khởi động engine đồng bộ (gọi khi app khởi chạy).
     */
    init: function () {
      const self = this;

      // Lắng nghe trạng thái mạng trình duyệt
      window.addEventListener("online", function () {
        self.backoffMs = DEFAULT_BACKOFF_MS;
        self.updateStatusUI();
        self.sync(true).catch(function () {});
      });

      window.addEventListener("offline", function () {
        self.status = "offline";
        self.updateStatusUI("Server không truy cập được — đang dùng dữ liệu đã tải", "offline");
      });

      // Lắng nghe khi tab hoạt động trở lại
      document.addEventListener("visibilitychange", function () {
        if (!document.hidden && navigator.onLine) {
          self.sync().catch(function () {});
        }
      });

      // Cập nhật UI ban đầu từ IndexedDB
      this.updateStatusUI();

      // Đồng bộ lần đầu nếu có auth token
      const hasToken = !!localStorage.getItem("auth_token");
      if (hasToken) {
        setTimeout(function () {
          self.sync().catch(function () {});
        }, 1000);
      }

      // Vòng lặp đồng bộ định kỳ nền (mỗi 45s)
      setInterval(function () {
        if (!self.isSyncing && navigator.onLine && localStorage.getItem("auth_token")) {
          self.sync().catch(function () {});
        }
      }, 45000);
    },

    /**
     * Cập nhật chỉ báo đồng bộ trên thanh tiêu đề Topbar.
     */
    updateStatusUI: async function (overrideMsg, stateClass) {
      const textEl = document.getElementById("syncStatusText");
      const dotEl = document.getElementById("syncDot");
      const btnEl = document.getElementById("syncStatusBtn");
      if (window.FocusDeskDeviceRole && typeof window.FocusDeskDeviceRole.updateWaitingAnswersNotice === "function") {
        window.FocusDeskDeviceRole.updateWaitingAnswersNotice().catch(function () {});
      }
      if (!textEl || !dotEl) return;

      if (overrideMsg) {
        textEl.textContent = overrideMsg;
        if (btnEl) btnEl.title = overrideMsg + " (Bấm để thử lại)";
        dotEl.className = "sync-dot " + (stateClass || "");
        return;
      }

      if (!navigator.onLine || this.status === "offline") {
        textEl.textContent = "Server không truy cập được — đang dùng dữ liệu đã tải";
        if (btnEl) btnEl.title = "Server không truy cập được — đang dùng dữ liệu đã tải (Bấm để thử lại)";
        dotEl.className = "sync-dot offline";
        return;
      }

      if (this.isSyncing) {
        textEl.textContent = "Đang đồng bộ...";
        dotEl.className = "sync-dot syncing";
        return;
      }

      // Đếm số lượng mục đang chờ (chỉ của user hiện tại khi đã đăng nhập)
      const snap = FocusDeskSession.snapshot();
      let pendingCount = 0;
      let failedCount = 0;
      const hasToken = !!localStorage.getItem("auth_token");
      if (!hasToken) {
        this.lastSyncTime = null;
      } else if (window.FocusDeckDB) {
        try {
          const readFailed = typeof FocusDeckDB.getSyncFailed === "function"
            ? FocusDeckDB.getSyncFailed(snap.user)
            : FocusDeckDB.getMeta("sync_failed", []);
          const [evs, ups, failed] = await Promise.all([
            FocusDeckDB.getPendingSyncEvents(snap.user),
            FocusDeckDB.getPendingUploads(snap.user),
            readFailed,
          ]);
          failedCount = failed.length;
          pendingCount = (evs ? evs.length : 0) + (ups ? ups.length : 0);
        } catch (_) {}
        if (!FocusDeskSession.isCurrent(snap)) return;
      }

      if (failedCount) {
        const message = `${failedCount} thao tác chưa đồng bộ được`;
        textEl.textContent = message;
        if (btnEl) {
          btnEl.title = message;
          btnEl.setAttribute("aria-label", message);
        }
        dotEl.className = "sync-dot pending";
        return message;
      }

      if (btnEl) btnEl.setAttribute("aria-label", "Trạng thái đồng bộ");
      if (pendingCount > 0) {
        textEl.textContent = `Chờ đồng bộ (${pendingCount} mục)`;
        if (btnEl) btnEl.title = `Chờ đồng bộ (${pendingCount} mục) — Bấm để đồng bộ ngay`;
        dotEl.className = "sync-dot pending";
        return;
      }

      // Đã đồng bộ hoàn tất
      dotEl.className = "sync-dot";
      if (!this.lastSyncTime && window.FocusDeckDB) {
        try {
          const lastStr = await FocusDeckDB.getLastSyncedAt();
          if (!FocusDeskSession.isCurrent(snap)) return;
          if (lastStr) this.lastSyncTime = new Date(lastStr);
        } catch (_) {}
      }

      if (this.lastSyncTime) {
        const timeStr = this.lastSyncTime.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
        textEl.textContent = "Đã đồng bộ";
        if (btnEl) btnEl.title = `Đã đồng bộ lúc ${timeStr} (Bấm để làm mới)`;
      } else {
        textEl.textContent = "Đã đồng bộ";
        if (btnEl) btnEl.title = "Đã đồng bộ (Bấm để làm mới)";
      }
    },

    /**
     * Lập lịch thử lại khi thất bại với Exponential Backoff.
     */
    scheduleRetry: function (retryAt = null) {
      const self = this;
      if (this.retryTimer) clearTimeout(this.retryTimer);
      const delay = retryAt == null ? this.backoffMs : Math.max(0, retryAt - Date.now());
      if (retryAt == null) this.backoffMs = Math.min(this.backoffMs * 2, MAX_BACKOFF_MS);

      this.retryTimer = setTimeout(function () {
        if (navigator.onLine && localStorage.getItem("auth_token")) {
          self.sync().catch(function () {});
        }
      }, delay);
    },

    /**
     * Tiến trình đồng bộ chính 2 chiều (Non-blocking).
     * @param {boolean} [isManual] Có phải do người dùng chủ động bấm nút
     * @param {Object} [options] { skipRefresh?: boolean }
     */
    sync: async function (isManual = false, options = {}) {
      if (this.isSyncing) {
        if (this._syncPromise) return this._syncPromise;
        return;
      }
      if (!window.FocusDeckDB || !window.api) return;

      const token = localStorage.getItem("auth_token");
      if (!token) return;
      const syncUserId = typeof FocusDeckDB._currentUserId === "function"
        ? FocusDeckDB._currentUserId()
        : null;
      const snap = FocusDeskSession.snapshot();
      const owner = snap.owner;
      const sessionChanged = () => FocusDeckDB.currentOwner() !== owner;

      const skipRefresh = !!(options && options.skipRefresh);

      this.isSyncing = true;
      // A sign-out ends this run for the engine, so the next sign-in can start its own at once.
      const runId = {};
      this._run = runId;
      const finish = () => {
        if (this._run !== runId) return false;
        this._run = null;
        this.isSyncing = false;
        this._syncPromise = null;
        return true;
      };
      if (this.retryTimer) {
        clearTimeout(this.retryTimer);
        this.retryTimer = null;
      }

      const ask = (url, options = {}) => api(url, { timeoutMs: this.requestTimeoutMs, ...options }, snap);

      const run = async () => {
        await this.updateStatusUI("Đang đồng bộ...", "syncing");

        try {
          const deviceId = await FocusDeckDB.getDeviceId();
          if (sessionChanged()) return;

          // ==========================================
          // 1. PUSH: Đẩy sự kiện ngoại tuyến lên server
          // ==========================================
          // Only push the due prefix so newer events cannot overtake a retry.
          const queue = await FocusDeckDB.getPendingSyncEvents(syncUserId);
          const now = Date.now();
          const blocked = FocusDeskDesktop.on ? -1 : queue.findIndex(event => event.next_retry_at > now);
          const pendingEvents = blocked < 0 ? queue : queue.slice(0, blocked);
          let retryAt = queue[blocked]?.next_retry_at;
          const recordFailures = async failures => {
            const next = await FocusDeckDB.recordSyncFailures(failures, owner);
            if (next != null) retryAt = Math.min(retryAt ?? Infinity, next);
            // A refusal changes the numbers of a session, and the pull after it may be empty.
            if (window.refreshDailyPlan) window.refreshDailyPlan().catch(function () {});
          };
          if (pendingEvents.length > 0) {
            // Also when the browser says it is offline: the server on this computer can still be reached.
            await FocusDeckDB.markSyncAttempted(pendingEvents);
            if (sessionChanged()) return;
            const pushPayload = {
              device_id: deviceId,
              events: pendingEvents.map(function (ev) {
                return {
                  event_id: ev.event_id,
                  type: ev.type,
                  payload: ev.payload || {},
                  client_ts: ev.client_ts,
                };
              }),
            };

            let pushRes;
            try {
              pushRes = await ask("/api/sync/push", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(pushPayload),
              });
            } catch (err) {
              // Only a failed push counts. Network outages and later pull errors do not.
              const locked = ["DB_LOCKED", "DATABASE_LOCKED", "SQLITE_BUSY", "SQLITE_LOCKED"].includes(err.code)
                || /database (?:is )?locked/i.test(err.message);
              if (!locked && err.status !== 429 && !(err.status >= 500 && err.status < 600)) {
                throw err;
              }
              const code = err.code || (locked ? "DB_LOCKED" : `HTTP_${err.status}`);
              await recordFailures(
                pendingEvents.map(({event_id}) => ({event_id, code, transient: true}))
              );
              if (sessionChanged() || !finish()) return;
              this.status = "idle";
              if (retryAt) this.scheduleRetry(retryAt);
              else this.backoffMs = DEFAULT_BACKOFF_MS;
              const message = await this.updateStatusUI();
              if (isManual && message && window.showToast && !sessionChanged()) window.showToast(message);
              return;
            }

            if (sessionChanged()) return;

            // Xóa các sự kiện đã được accepted hoặc duplicate
            const toRemove = [];
            if (pushRes && Array.isArray(pushRes.accepted)) {
              toRemove.push(...pushRes.accepted);
            }
            if (pushRes && Array.isArray(pushRes.duplicate)) {
              toRemove.push(...pushRes.duplicate);
            }
            if (Array.isArray(pushRes?.rejected) && pushRes.rejected.length) {
              await recordFailures(
                pushRes.rejected.map(({event_id, code}) => ({
                  event_id, code, transient: code === "INTERNAL_ERROR",
                }))
              );
            }

            if (toRemove.length > 0) {
              const acknowledged = new Set(toRemove);
              const answerResults = new Map();
              // Queue order determines the last result, even across accepted and duplicate.
              for (const {event_id, type, payload} of pendingEvents) {
                if (type !== "answer" || !acknowledged.has(event_id)) continue;
                const result = pushRes.results?.[event_id];
                if (result && payload?.question_id != null) {
                  answerResults.set(payload.question_id, result);
                }
              }
              await FocusDeckDB.removeSyncEvents(toRemove, answerResults, owner);
            }
          }

          // ==========================================
          // 2. PULL: Kéo delta changes từ cursor
          // ==========================================
          let hasMore = true;
          let anyChangesApplied = false;

          while (hasMore) {
            if (sessionChanged()) return;
            const cursor = await FocusDeckDB.getOwnedCursor(owner);
            if (cursor === null) return;
            const askedAt = Date.now();
            const pullRes = await ask(`/api/sync/pull?cursor=${cursor}&limit=500`);

            if (!pullRes || sessionChanged()) return;

            // One transaction per page: rows, deletions and cursor, only while the cache is ours.
            if (!(await FocusDeckDB.applyPull(pullRes, owner, askedAt))) return;
            const rows = Object.values(pullRes.changes || {}).flat().length;
            if (rows > 0 || pullRes.deleted?.length > 0) anyChangesApplied = true;

            hasMore = !!pullRes.has_more;
          }

          // ==========================================
          // 3. UPLOAD: Đẩy các file đang chờ trong upload_queue
          // ==========================================
          if (sessionChanged()) return;
          const pendingUploads = await FocusDeckDB.getPendingUploads(syncUserId);
          if (pendingUploads && pendingUploads.length > 0) {
            for (const up of pendingUploads) {
              if (sessionChanged()) return;
              if (up.status === "pending" || up.status === "failed") {
                try {
                  let sha = up.sha256;
                  if (!sha && up.file_blob && typeof crypto !== "undefined" && crypto.subtle) {
                    try {
                      const buf = await up.file_blob.arrayBuffer();
                      const hashBuf = await crypto.subtle.digest("SHA-256", buf);
                      sha = Array.from(new Uint8Array(hashBuf)).map(function (b) {
                        return b.toString(16).padStart(2, "0");
                      }).join("");
                    } catch (_) {}
                  }

                  if (sessionChanged()) return;
                  const fd = new FormData();
                  fd.append("file", up.file_blob, up.filename);
                  fd.append("subject_id", up.subject_id);
                  fd.append("upload_id", up.upload_id);
                  fd.append("sha256", sha || "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");

                  const res = await ask("/api/uploads", {
                    method: "POST",
                    body: fd,
                    timeoutMs: this.requestTimeoutMs + up.file_blob.size / 50, // 50 KB/s or it is sent again later
                  });

                  if (res && res.job_id) {
                    // Đã được nhận vào pipeline xử lý -> xóa khỏi upload_queue
                    await FocusDeckDB.removeUpload(up.upload_id);
                    // Lưu job vào store jobs
                    await FocusDeckDB.put("jobs", {
                      id: res.job_id,
                      subject_id: up.subject_id,
                      filename: up.filename,
                      status: "received", // Whatever it is by now, step 4 asks for the whole of it.
                      progress: 0.1,
                    }, owner);
                    anyChangesApplied = true;
                  }
                } catch (upErr) {
                  console.warn(`Lỗi đẩy upload ${up.upload_id}:`, upErr);
                }
              }
            }
          }

          // ==========================================
          // 4. JOBS: Kiểm tra trạng thái jobs đang chạy
          // ==========================================
          const allJobs = await FocusDeckDB.getJobs();
          if (sessionChanged()) return;
          const activeJobs = allJobs.filter(function (j) {
            return j.status !== "ready" && j.status !== "failed";
          });
          if (activeJobs.length > 0) {
            try {
              const ids = activeJobs.map(function (j) { return j.id; }).join(",");
              const freshJobs = await ask(`/api/jobs?ids=${ids}`);
              if (Array.isArray(freshJobs)) {
                await FocusDeckDB.saveJobs(freshJobs, owner);
                anyChangesApplied = true;
              }
            } catch (jobErr) {
              console.warn("Lỗi kiểm tra trạng thái jobs:", jobErr);
            }
          }

          // ==========================================
          // 5. Hoàn tất chu kỳ đồng bộ thành công
          // ==========================================
          if (sessionChanged() || !finish()) return;
          this.status = "idle";
          this.lastSyncTime = new Date();
          if (retryAt) this.scheduleRetry(retryAt);
          else this.backoffMs = DEFAULT_BACKOFF_MS;
          await FocusDeckDB.setLastSyncedAt(this.lastSyncTime.toISOString(), owner);
          if (sessionChanged()) return;

          // Another browser may have become the main device (C20).
          if (window.FocusDeskDeviceRole) window.FocusDeskDeviceRole.refreshIfOld(snap);

          // Cập nhật lại UI nếu có dữ liệu mới kéo về
          if (!skipRefresh && anyChangesApplied && window.refreshAll) {
            window.refreshAll().catch(function () {});
          }

          const message = await this.updateStatusUI();

          if (isManual && window.showToast && !sessionChanged()) {
            window.showToast(message || (retryAt ? "Chờ đồng bộ" : "Đã đồng bộ thành công với server!"));
          }
        } catch (err) {
          if (!finish() || sessionChanged()) return;
          // Phân biệt lỗi mất mạng / server không phản hồi với lỗi khác
          const isNetworkError =
            !navigator.onLine ||
            err.message.includes("Failed to fetch") ||
            err.message.includes("NetworkError") ||
            err.message.includes("502") ||
            err.message.includes("503") ||
            err.message.includes("504") ||
            err.message.includes("ECONNREFUSED");

          if (isNetworkError) {
            this.status = "offline";
            await this.updateStatusUI("Server không truy cập được — đang dùng dữ liệu đã tải", "offline");
          } else {
            console.warn("Sync error:", err);
            await this.updateStatusUI();
          }

          this.scheduleRetry();
        } finally {
          finish();
        }
      };

      this._syncPromise = run();
      return this._syncPromise;
    },

    resetUserState: function () {
      this._run = null;
      this.isSyncing = false;
      this._syncPromise = null;
      this.lastSyncTime = null;
      this.status = "idle";
      this.backoffMs = DEFAULT_BACKOFF_MS;
      if (this.retryTimer) {
        clearTimeout(this.retryTimer);
        this.retryTimer = null;
      }
      this.updateStatusUI();
    },
  };

  window.FocusDeckSync = FocusDeckSync;
})(window);
