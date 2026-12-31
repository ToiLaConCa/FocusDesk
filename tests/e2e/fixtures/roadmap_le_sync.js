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

  const DEFAULT_BACKOFF_MS = 5000;
  const MAX_BACKOFF_MS = 60000;

  const FocusDeckSync = {
    isSyncing: false,
    _syncPromise: null,
    lastSyncTime: null,
    backoffMs: DEFAULT_BACKOFF_MS,
    retryTimer: null,
    status: "idle", // "idle" | "syncing" | "offline"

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

      // Đếm số lượng mục đang chờ
      let pendingCount = 0;
      if (window.FocusDeckDB) {
        try {
          const [evs, ups] = await Promise.all([
            FocusDeckDB.getPendingSyncEvents(),
            FocusDeckDB.getPendingUploads(),
          ]);
          pendingCount = (evs ? evs.length : 0) + (ups ? ups.length : 0);
        } catch (_) {}
      }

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
    scheduleRetry: function () {
      const self = this;
      if (this.retryTimer) clearTimeout(this.retryTimer);
      const delay = this.backoffMs;
      this.backoffMs = Math.min(this.backoffMs * 1.5, MAX_BACKOFF_MS);

      this.retryTimer = setTimeout(function () {
        if (navigator.onLine && localStorage.getItem("auth_token")) {
          self.sync().catch(function () {});
        }
      }, delay);
    },

    /**
     * Tiến trình đồng bộ chính 2 chiều (Non-blocking).
     * @param {boolean} [isManual] Có phải do người dùng chủ động bấm nút
     * @param {Object} [options] { skipPrefetch?: boolean, skipRefresh?: boolean }
     */
    sync: async function (isManual = false, options = {}) {
      if (this.isSyncing) {
        if (this._syncPromise) return this._syncPromise;
        return;
      }
      if (!window.FocusDeckDB || !window.api) return;

      const token = localStorage.getItem("auth_token");
      if (!token) return;

      const skipPrefetch = !!(options && options.skipPrefetch);
      const skipRefresh = !!(options && options.skipRefresh);

      this.isSyncing = true;
      if (this.retryTimer) {
        clearTimeout(this.retryTimer);
        this.retryTimer = null;
      }

      const run = async () => {
        await this.updateStatusUI("Đang đồng bộ...", "syncing");

        try {
          const deviceId = await FocusDeckDB.getDeviceId();

          // ==========================================
          // 1. PUSH: Đẩy sự kiện ngoại tuyến lên server
          // ==========================================
          const pendingEvents = await FocusDeckDB.getPendingSyncEvents();
          if (pendingEvents && pendingEvents.length > 0) {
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

            const pushRes = await api("/api/sync/push", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(pushPayload),
            });

            // Xóa các sự kiện đã được accepted hoặc duplicate
            const toRemove = [];
            if (pushRes && Array.isArray(pushRes.accepted)) {
              toRemove.push(...pushRes.accepted);
            }
            if (pushRes && Array.isArray(pushRes.duplicate)) {
              toRemove.push(...pushRes.duplicate);
            }
            if (pushRes && Array.isArray(pushRes.rejected)) {
              // Sự kiện bị reject do lỗi vĩnh viễn (thiếu id, format sai...) cũng xóa để không kẹt hàng đợi
              pushRes.rejected.forEach(function (r) {
                if (r.event_id) toRemove.push(r.event_id);
              });
            }

            if (toRemove.length > 0) {
              await FocusDeckDB.removeSyncEvents(toRemove);
            }
          }

          // ==========================================
          // 2. PULL: Kéo delta changes từ cursor
          // ==========================================
          let hasMore = true;
          let anyChangesApplied = false;

          while (hasMore) {
            const cursor = await FocusDeckDB.getSyncCursor();
            const pullRes = await api(`/api/sync/pull?cursor=${cursor}&limit=500`);

            if (!pullRes) break;

            const changes = pullRes.changes || {};
            const deleted = pullRes.deleted || [];

            // Cập nhật các bảng thực thể
            if (Array.isArray(changes.subjects) && changes.subjects.length > 0) {
              await FocusDeckDB.saveSubjects(changes.subjects);
              anyChangesApplied = true;
            }
            if (Array.isArray(changes.documents) && changes.documents.length > 0) {
              await FocusDeckDB.saveDocuments(changes.documents);
              anyChangesApplied = true;
            }
            if (Array.isArray(changes.sessions) && changes.sessions.length > 0 && typeof FocusDeckDB.saveSessions === "function") {
              await FocusDeckDB.saveSessions(changes.sessions);
              anyChangesApplied = true;
            }
            if (Array.isArray(changes.questions) && changes.questions.length > 0) {
              await FocusDeckDB.saveQuestions(changes.questions);
              anyChangesApplied = true;
            }
            if (Array.isArray(changes.notes) && changes.notes.length > 0) {
              await FocusDeckDB.saveNotes(changes.notes);
              anyChangesApplied = true;
            }
            if (Array.isArray(changes.jobs) && changes.jobs.length > 0) {
              await FocusDeckDB.saveJobs(changes.jobs);
              anyChangesApplied = true;
            }

            // Xử lý các bản ghi đã bị xóa
            if (Array.isArray(deleted) && deleted.length > 0) {
              for (const item of deleted) {
                const entity = item.entity;
                const id = Number(item.id) || item.id;
                if (entity === "question") await FocusDeckDB.delete("questions", id);
                else if (entity === "note") await FocusDeckDB.delete("notes", id);
                else if (entity === "subject") await FocusDeckDB.delete("subjects", id);
                else if (entity === "document") await FocusDeckDB.delete("documents", id);
                else if (entity === "session") await FocusDeckDB.delete("sessions", id);
                else if (entity === "job") await FocusDeckDB.delete("jobs", id);
              }
              anyChangesApplied = true;
            }

            // Cập nhật cursor mới
            if (typeof pullRes.cursor === "number") {
              await FocusDeckDB.setSyncCursor(pullRes.cursor);
            }

            hasMore = !!pullRes.has_more;
          }

          // ==========================================
          // 3. UPLOAD: Đẩy các file đang chờ trong upload_queue
          // ==========================================
          const pendingUploads = await FocusDeckDB.getPendingUploads();
          if (pendingUploads && pendingUploads.length > 0) {
            for (const up of pendingUploads) {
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

                  const fd = new FormData();
                  fd.append("file", up.file_blob, up.filename);
                  fd.append("subject_id", up.subject_id);
                  fd.append("upload_id", up.upload_id);
                  fd.append("sha256", sha || "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");

                  const res = await api("/api/uploads", {
                    method: "POST",
                    body: fd,
                  });

                  if (res && res.job_id) {
                    // Đã được nhận vào pipeline xử lý -> xóa khỏi upload_queue
                    await FocusDeckDB.removeUpload(up.upload_id);
                    // Lưu job vào store jobs
                    await FocusDeckDB.put("jobs", {
                      id: res.job_id,
                      subject_id: up.subject_id,
                      filename: up.filename,
                      status: res.status || "received",
                      progress: 0.1,
                    });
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
          const activeJobs = allJobs.filter(function (j) {
            return j.status !== "ready" && j.status !== "failed";
          });
          if (activeJobs.length > 0) {
            try {
              const ids = activeJobs.map(function (j) { return j.id; }).join(",");
              const freshJobs = await api(`/api/jobs?ids=${ids}`);
              if (Array.isArray(freshJobs)) {
                await FocusDeckDB.saveJobs(freshJobs);
                anyChangesApplied = true;
              }
            } catch (jobErr) {
              console.warn("Lỗi kiểm tra trạng thái jobs:", jobErr);
            }
          }

          // ==========================================
          // 5. PREFETCH: Gọi sinh trước nếu có môn đang chọn
          // ==========================================
          if (!skipPrefetch && window.state && window.state.activeSubjectId) {
            try {
              await api(`/api/subjects/${window.state.activeSubjectId}/prefetch`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ days_ahead: 1 }),
              });
            } catch (_) {
              // Bỏ qua lỗi quota/busy khi prefetch
            }
          }

          // ==========================================
          // 6. Hoàn tất chu kỳ đồng bộ thành công
          // ==========================================
          this.status = "idle";
          this.isSyncing = false;
          this._syncPromise = null;
          this.lastSyncTime = new Date();
          this.backoffMs = DEFAULT_BACKOFF_MS;
          await FocusDeckDB.setLastSyncedAt(this.lastSyncTime.toISOString());

          // Cập nhật lại UI nếu có dữ liệu mới kéo về
          if (!skipRefresh && anyChangesApplied && window.refreshAll) {
            window.refreshAll().catch(function () {});
          }

          await this.updateStatusUI();

          if (isManual && window.showToast) {
            window.showToast("Đã đồng bộ thành công với server!");
          }
        } catch (err) {
          this.isSyncing = false;
          this._syncPromise = null;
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
          this.isSyncing = false;
          this._syncPromise = null;
        }
      };

      this._syncPromise = run();
      return this._syncPromise;
    },
  };

  window.FocusDeckSync = FocusDeckSync;
})(window);
