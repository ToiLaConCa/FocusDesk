/**
 * FocusDeckDB - Kho dữ liệu cục bộ IndexedDB (CONTRACT C9 & Milestone M7 - F8)
 * Quản lý cơ sở dữ liệu `focusdeck_db` thuần (không dependency ngoài)
 * 
 * Stores:
 * - subjects: Danh sách môn học
 * - documents: Danh sách tài liệu môn học
 * - questions: Ngân hàng câu hỏi luyện tập & flashcards
 * - notes: Ghi chú cá nhân (hỗ trợ client_id & client_ts)
 * - jobs: Bản ghi các jobs upload / prefetch
 * - sync_queue: Hàng chờ sự kiện ngoại tuyến (append-only)
 * - upload_queue: Hàng chờ tải lên ngoại tuyến (lưu binary File/Blob)
 * - meta: Thông số đồng bộ (cursor, device_id, last_synced_at)
 */

(function (window) {
  "use strict";

  const Count = window.FocusDeskSessionCount;

  const DB_NAME = "focusdeck_db";
  const DB_VERSION = 2;

  let _dbPromise = null;

  function _currentUserId() {
    try {
      if (!window.localStorage || !window.localStorage.getItem("auth_token")) return null;
      var raw = window.localStorage.getItem("auth_user");
      if (!raw) return null;
      var user = JSON.parse(raw);
      if (user && (user.id || user.username)) {
        return String(user.id || user.username);
      }
    } catch (_) {}
    return null;
  }

  // The cache belongs to one sign-in, not only to one user: after signing out and in again, a late
  // answer to the earlier sign-in must not write. The token itself is never stored here.
  function _currentOwner() {
    const uid = _currentUserId();
    if (!uid) return null;
    return _ownerOf(uid, window.localStorage.getItem("auth_token"));
  }

  function _ownerOf(uid, token) {
    let hash = 0x811c9dc5;
    for (let i = 0; i < token.length; i += 1) {
      hash = Math.imul(hash ^ token.charCodeAt(i), 0x01000193);
    }
    return `${uid}#${(hash >>> 0).toString(16)}`;
  }

  function _userOf(owner) {
    return typeof owner === "string" ? owner.slice(0, owner.lastIndexOf("#")) : null;
  }

  const CACHE_STORES = ["subjects", "documents", "questions", "notes", "jobs", "sessions"];

  // Meta rows that are not cache: they belong to the device, or name their user in the key or the value.
  function _isKeptMeta(key) {
    return ["device_id", "sync_seq", "sync_failed", "cache_owner"].includes(key) || /^(counted:.+:\d+|reviewed:.+)$/.test(key);
  }

  // Runs step(item, next) one after the other, so that a step reads what the step before wrote in the same transaction.
  function _inOrder(items, step) {
    const run = (n) => { if (n < items.length) step(items[n], () => run(n + 1)); };
    run(0);
  }

  // A note written offline has the time in ms as its id until the server gives it one (docs/CONTRACT.md C9).
  const isTemporaryNote = (id) => id >= 1e12;

  // The server's row takes the place of the temporary one. Two rows of the server are two notes, whatever their client_id.
  function _putNotes(tx, rows) {
    const notes = tx.objectStore("notes");
    for (const row of rows) {
      notes.put(row);
      if (!row.client_id || isTemporaryNote(row.id)) continue;
      const same = notes.index("client_id").getAllKeys(row.client_id);
      same.onsuccess = () => same.result.filter(isTemporaryNote).forEach((id) => notes.delete(id));
    }
  }

  // The newest change of this note still to be sent. Which note an event means: the server's rule (docs/CONTRACT.md C9).
  function _waitingChange(events, note) {
    return events.filter(({ type, payload }) => type.startsWith("note_") && (isTemporaryNote(payload.id)
      ? Boolean(payload.client_id) && payload.client_id === note.client_id
      : payload.id === note.id)).sort((a, b) => (a.seq || 0) - (b.seq || 0)).pop();
  }

  /**
   * Note rows from the server. A note with a change still to be sent is newer here: its row is not touched.
   * `waitingThen`: events that waited when the rows were asked for; the rows are older than those too.
   * `show` gets the list to show: the server's, with the waiting changes in it.
   */
  function _putServerNotes(tx, rows, user, waitingThen = [], show = () => {}) {
    const queue = tx.objectStore("sync_queue").getAll();
    const stored = tx.objectStore("notes").getAll();
    stored.onsuccess = () => {
      const events = [...waitingThen, ...queue.result.filter((ev) => _belongsToUser(ev, user))];
      _putNotes(tx, rows.filter((row) => !_waitingChange(events, row)));
      show(rows.flatMap((row) => {
        const change = _waitingChange(events, row);
        if (!change) return row;
        if (change.type === "note_delete") return [];
        const here = stored.result.find((note) => note.id === row.id) ||
          stored.result.find((note) => isTemporaryNote(note.id) && note.client_id && note.client_id === row.client_id);
        // Not stored: a sign-out emptied the notes and kept the queue.
        const { title, content_md } = change.payload;
        return { ...row, ...(here || { title, content_md }) };
      }));
    };
  }

  // Session rows from the server. The one place that adds what the server does not know yet, in the same transaction.
  function _putServerSessions(tx, rows, user, askedAt) {
    if (rows.length === 0) return;
    const meta = tx.objectStore("meta");
    const sessions = tx.objectStore("sessions");
    const failed = meta.get("sync_failed");
    const queued = tx.objectStore("sync_queue").getAll();
    queued.onsuccess = () => _inOrder(rows, (row, next) => {
      const key = Count.countedKey(user, row.id);
      const stored = sessions.get(row.id);
      const listed = meta.get(key);
      listed.onsuccess = () => {
        const merged = Count.mergeServerRow(
          row, stored.result, listed.result?.value, failed.result?.value, queued.result, user, new Date().toISOString(), askedAt
        );
        if (merged) {
          sessions.put(merged.row);
          if (Object.keys(merged.counted).length > 0) meta.put({ key, value: merged.counted });
        }
        next();
      };
    });
  }

  // The server has these answers: from now on the list remembers them instead of the queue.
  function _countAcknowledged(meta, events) {
    const counting = events.filter((event) =>
      event.type === "answer" && !event.retry && !event.repeat && event.count_session_id != null);
    _inOrder(counting, (event, next) => {
      const key = Count.countedKey(event.user_id, event.count_session_id);
      const listed = meta.get(key);
      listed.onsuccess = () => {
        const counted = listed.result?.value || {};
        const qid = String(event.payload.question_id);
        if (!counted[qid]) {
          meta.put({ key, value: { ...counted, [qid]: { eventId: event.event_id, correct: Boolean(event.correct) } } });
        }
        next();
      };
    });
  }

  // Answers no longer in the queue without a confirmation: {event, unsure}. Refused ones no longer count.
  function _uncountRefused(tx, answers, owner) {
    const meta = tx.objectStore("meta");
    const sessions = tx.objectStore("sessions");
    const held = meta.get("cache_owner");
    const counting = answers.filter((event) => event.type === "answer" && event.count_session_id != null);
    _inOrder(counting, (event, next) => {
      const user = event.user_id || _userOf(owner);
      const key = Count.countedKey(user, event.count_session_id);
      const listed = meta.get(key);
      const stored = sessions.get(event.count_session_id);
      stored.onsuccess = () => {
        const mine = _userOf(owner) === user && (!held.result || held.result.value === owner);
        const left = Count.withoutAnswer(mine ? stored.result : null, listed.result?.value, event, false, new Date().toISOString());
        if (left) meta.put({ key, value: left.counted });
        if (left?.row) sessions.put(left.row);
        next();
      };
    });
  }

  // The one way to write the cache (docs/ARCHITECTURE.md rule 3). Runs write(tx) only if the cache
  // still belongs to `owner`, checked in the same transaction. Resolves to whether it wrote.
  async function _writeCache(db, stores, owner, write) {
    const idb = await db.open();
    return new Promise((resolve, reject) => {
      const tx = idb.transaction([...new Set([...stores, "meta"])], "readwrite");
      let wrote = false;
      let failure = null;
      const held = tx.objectStore("meta").get("cache_owner");
      held.onsuccess = () => {
        try {
          if (!held.result) tx.objectStore("meta").put({ key: "cache_owner", value: owner });
          else if (held.result.value !== owner) return;
          write(tx);
          wrote = true;
        } catch (err) {
          failure = err;
          tx.abort();
        }
      };
      tx.oncomplete = () => resolve(wrote);
      tx.onabort = () => reject(failure || tx.error);
    });
  }

  function _emptyCacheInTx(tx) {
    CACHE_STORES.forEach((name) => tx.objectStore(name).clear());
    const meta = tx.objectStore("meta");
    const keys = meta.getAllKeys();
    keys.onsuccess = () => keys.result.filter((key) => !_isKeptMeta(key)).forEach((key) => meta.delete(key));
  }

  // Lists written before they named their account belong to whoever holds the cache.
  function _adoptCountedLists(meta, user) {
    const keys = meta.getAllKeys(IDBKeyRange.bound("counted:", "counted:\uffff"));
    keys.onsuccess = () => {
      for (const old of keys.result.filter((key) => /^counted:\d+$/.test(key))) {
        const listed = meta.get(old);
        listed.onsuccess = () => {
          meta.put({ key: Count.countedKey(user, old.slice("counted:".length)), value: listed.result.value });
          meta.delete(old);
        };
      }
    };
  }

  function _belongsToUser(record, uid) {
    if (!record) return false;
    return uid ? record.user_id === uid : !record.user_id;
  }

  // Entries queued before queues were tagged have no user_id. The first signed-in user to read them
  // owns them (the old code sent them under whoever was signed in).
  async function _adoptUntagged(db, uid) {
    if (!uid) return;
    for (const store of ["sync_queue", "upload_queue"]) {
      for (const record of await db.getAll(store, (r) => !r.user_id)) {
        await db.put(store, { ...record, user_id: uid });
      }
    }
    const failed = await db.getMeta("sync_failed", []);
    if (Array.isArray(failed) && failed.some((item) => item && !item.user_id)) {
      await db.setMeta("sync_failed", failed.map((item) => (item && !item.user_id ? { ...item, user_id: uid } : item)));
    }
  }

  function pendingAnswerIds(events) {
    const ids = new Set();
    for (const event of events) {
      if (event.type === "answer" && event.payload?.question_id != null) {
        ids.add(event.payload.question_id);
      }
    }
    return ids;
  }

  function writeAnswerResult(store, questionId, result) {
    const request = store.get(questionId);
    request.onsuccess = () => {
      if (!request.result) return;
      const {repetitions, interval_days, ease_factor, next_review_date} = result;
      store.put({...request.result, repetitions, interval_days, ease_factor, next_review_date});
    };
  }

  function buildSyncRecord(type, payload, client_ts, eventId, uuidFn) {
    var id = eventId || uuidFn();
    var ts = client_ts || new Date().toISOString();
    return {
      event_id: id,
      type: type,
      payload: payload || {},
      client_ts: ts,
      created_at: new Date().toISOString()
    };
  }

  function queueSyncRecordInTx(tx, record, onError) {
    var meta = tx.objectStore("meta");
    var queue = tx.objectStore("sync_queue");
    var existing = queue.getKey(record.event_id);
    var counter = meta.get("sync_seq");
    counter.onsuccess = function () {
      try {
        if (existing.result !== undefined) return;
        record.seq = (counter.result?.value || 0) + 1;
        meta.put({ key: "sync_seq", value: record.seq });
        queue.add(record);
      } catch (err) {
        if (typeof onError === "function") onError(err);
        try { tx.abort(); } catch (_) {}
      }
    };
  }

  const FocusDeckDB = {
    _currentUserId: _currentUserId,
    currentOwner: _currentOwner,
    ownerOf: _ownerOf,

    /**
     * Sinh UUIDv4 (ưu tiên crypto.randomUUID).
     */
    uuid: function () {
      if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
        try {
          return crypto.randomUUID();
        } catch (_) {}
      }
      return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, function (c) {
        var r = (Math.random() * 16) | 0;
        var v = c === "x" ? r : (r & 0x3) | 0x8;
        return v.toString(16);
      });
    },

    /**
     * Mở và khởi tạo IndexedDB focusdeck_db với đầy đủ 8 stores.
     * @returns {Promise<IDBDatabase>}
     */
    open: function () {
      if (_dbPromise) return _dbPromise;

      _dbPromise = new Promise(function (resolve, reject) {
        if (!window.indexedDB) {
          reject(new Error("Trình duyệt không hỗ trợ IndexedDB."));
          return;
        }

        var req = window.indexedDB.open(DB_NAME, DB_VERSION);

        req.onupgradeneeded = function (event) {
          var db = event.target.result;

          // 1. subjects: môn học
          if (!db.objectStoreNames.contains("subjects")) {
            db.createObjectStore("subjects", { keyPath: "id" });
          }

          // 2. documents: metadata tài liệu
          if (!db.objectStoreNames.contains("documents")) {
            var docStore = db.createObjectStore("documents", { keyPath: "id" });
            docStore.createIndex("subject_id", "subject_id", { unique: false });
          }

          // 3. questions: câu hỏi & flashcard
          if (!db.objectStoreNames.contains("questions")) {
            var qStore = db.createObjectStore("questions", { keyPath: "id" });
            qStore.createIndex("subject_id", "subject_id", { unique: false });
          }

          // 4. notes: ghi chú (hỗ trợ client_id & client_ts)
          if (!db.objectStoreNames.contains("notes")) {
            var noteStore = db.createObjectStore("notes", { keyPath: "id" });
            noteStore.createIndex("client_id", "client_id", { unique: false });
            noteStore.createIndex("subject_id", "subject_id", { unique: false });
          }

          // 5. jobs: trạng thái job upload / prefetch
          if (!db.objectStoreNames.contains("jobs")) {
            var jobStore = db.createObjectStore("jobs", { keyPath: "id" });
            jobStore.createIndex("status", "status", { unique: false });
          }

          // 6. sync_queue: hàng chờ sự kiện ngoại tuyến (append-only)
          if (!db.objectStoreNames.contains("sync_queue")) {
            db.createObjectStore("sync_queue", { keyPath: "event_id" });
          }

          // 7. upload_queue: hàng chờ upload khi offline (lưu File/Blob thật)
          if (!db.objectStoreNames.contains("upload_queue")) {
            var upStore = db.createObjectStore("upload_queue", { keyPath: "upload_id" });
            upStore.createIndex("subject_id", "subject_id", { unique: false });
          }

          // 8. meta: thông số đồng bộ (cursor, device_id, last_synced_at)
          if (!db.objectStoreNames.contains("meta")) {
            db.createObjectStore("meta", { keyPath: "key" });
          }

          // 9. sessions: phiên học theo ngày (dùng cho daylock & học offline)
          if (!db.objectStoreNames.contains("sessions")) {
            var sessStore = db.createObjectStore("sessions", { keyPath: "id" });
            sessStore.createIndex("subject_id", "subject_id", { unique: false });
          }
        };

        req.onsuccess = function (event) {
          var db = event.target.result;
          db.onversionchange = function () {
            db.close();
            _dbPromise = null;
          };
          resolve(db);
        };

        req.onerror = function (event) {
          _dbPromise = null;
          reject(event.target.error || new Error("Không thể mở IndexedDB focusdeck_db"));
        };
      });

      return _dbPromise;
    },

    /**
     * Khởi tạo ban đầu (gọi lúc app startup).
     */
    init: async function () {
      var db = await this.open();
      // Đảm bảo device_id đã tồn tại
      await this.getDeviceId();
      return db;
    },

    /**
     * Lấy 1 bản ghi theo key.
     */
    get: async function (storeName, key) {
      var db = await this.open();
      return new Promise(function (resolve, reject) {
        var tx = db.transaction(storeName, "readonly");
        var store = tx.objectStore(storeName);
        var req = store.get(key);
        req.onsuccess = function () { resolve(req.result || null); };
        req.onerror = function () { reject(req.error); };
      });
    },

    /**
     * Lấy tất cả bản ghi trong store (tùy chọn hàm lọc).
     */
    getAll: async function (storeName, filterFn) {
      var db = await this.open();
      return new Promise(function (resolve, reject) {
        var tx = db.transaction(storeName, "readonly");
        var store = tx.objectStore(storeName);
        var req = store.getAll();
        req.onsuccess = function () {
          var items = req.result || [];
          if (typeof filterFn === "function") {
            items = items.filter(filterFn);
          }
          resolve(items);
        };
        req.onerror = function () { reject(req.error); };
      });
    },

    /**
     * Lấy danh sách theo index.
     */
    getAllByIndex: async function (storeName, indexName, queryValue) {
      var db = await this.open();
      return new Promise(function (resolve, reject) {
        var tx = db.transaction(storeName, "readonly");
        var store = tx.objectStore(storeName);
        var index = store.index(indexName);
        var req = index.getAll(queryValue);
        req.onsuccess = function () { resolve(req.result || []); };
        req.onerror = function () { reject(req.error); };
      });
    },

    /**
     * Ghi/xóa. Với kho cache, `owner` là chủ chốt lúc bắt đầu việc (FocusDeckDB.currentOwner());
     * kho đã đổi chủ thì không ghi gì. Hàng chờ gửi mang chủ trong từng bản ghi nên không bị chặn.
     */
    put: async function (storeName, item, owner = _currentOwner()) {
      return this.putMany(storeName, [item], owner);
    },

    putMany: async function (storeName, items, owner = _currentOwner()) {
      if (!Array.isArray(items) || items.length === 0) return false;
      return this._write(storeName, (store) => items.forEach((item) => store.put(item)), owner);
    },

    delete: async function (storeName, key, owner = _currentOwner()) {
      return this._write(storeName, (store) => store.delete(key), owner);
    },

    clear: async function (storeName, owner = _currentOwner()) {
      return this._write(storeName, (store) => store.clear(), owner);
    },

    _write: async function (storeName, write, owner) {
      if (CACHE_STORES.includes(storeName)) {
        return _writeCache(this, [storeName], owner, (tx) => write(tx.objectStore(storeName)));
      }
      const idb = await this.open();
      return new Promise((resolve, reject) => {
        const tx = idb.transaction(storeName, "readwrite");
        write(tx.objectStore(storeName));
        tx.oncomplete = () => resolve(true);
        tx.onabort = () => reject(tx.error);
      });
    },

    // ==========================================
    // Meta Store Helpers (cursor, device_id, last_synced_at)
    // ==========================================

    getMeta: async function (key, defaultValue) {
      var row = await this.get("meta", key);
      return row && row.value !== undefined ? row.value : (defaultValue !== undefined ? defaultValue : null);
    },

    setMeta: async function (key, value, owner = _currentOwner()) {
      const row = { key, value, updated_at: new Date().toISOString() };
      if (_isKeptMeta(key)) return this.put("meta", row);
      return _writeCache(this, [], owner, (tx) => tx.objectStore("meta").put(row));
    },

    getAskConfidence: function () {
      return this.getMeta("ask_confidence", true);
    },

    setAskConfidence: function (enabled, owner = _currentOwner()) {
      return this.setMeta("ask_confidence", enabled, owner);
    },

    getDeviceId: async function () {
      var id = await this.getMeta("device_id");
      if (!id) {
        id = "dev-" + this.uuid();
        await this.setMeta("device_id", id);
      }
      return id;
    },

    getSyncCursor: async function () {
      return this.getMeta("cursor", 0);
    },

    setSyncCursor: async function (cursor, owner = _currentOwner()) {
      return this.setMeta("cursor", Number(cursor) || 0, owner);
    },

    getLastSyncedAt: async function () {
      return this.getMeta("last_synced_at", null);
    },

    setLastSyncedAt: async function (isoString, owner = _currentOwner()) {
      return this.setMeta("last_synced_at", isoString || new Date().toISOString(), owner);
    },

    /** Cursor của cache nếu cache thuộc `owner`, ngược lại null (không được kéo tiếp từ cursor người khác). */
    getOwnedCursor: async function (owner) {
      const idb = await this.open();
      return new Promise((resolve, reject) => {
        const tx = idb.transaction("meta", "readonly");
        const held = tx.objectStore("meta").get("cache_owner");
        const cursor = tx.objectStore("meta").get("cursor");
        tx.oncomplete = () => {
          const mine = !held.result || held.result.value === owner;
          resolve(mine ? Number(cursor.result?.value) || 0 : null);
        };
        tx.onabort = () => reject(tx.error);
      });
    },

    /** Ghi một trang /sync/pull: dữ liệu, bản ghi bị xóa và cursor cùng một giao dịch. askedAt: lúc gửi yêu cầu (ms). */
    applyPull: async function (page, owner, askedAt) {
      const changes = page.changes || {};
      return _writeCache(this, [...CACHE_STORES, "sync_queue"], owner, (tx) => {
        _putServerSessions(tx, Array.isArray(changes.sessions) ? changes.sessions : [], _userOf(owner), askedAt);
        _putServerNotes(tx, Array.isArray(changes.notes) ? changes.notes : [], _userOf(owner));
        for (const name of CACHE_STORES.filter((store) => store !== "sessions" && store !== "notes")) {
          (Array.isArray(changes[name]) ? changes[name] : []).forEach((row) => tx.objectStore(name).put(row));
        }
        for (const { entity, id } of Array.isArray(page.deleted) ? page.deleted : []) {
          if (CACHE_STORES.includes(`${entity}s`)) tx.objectStore(`${entity}s`).delete(Number(id) || id);
          if (entity === "session") tx.objectStore("meta").delete(Count.countedKey(_userOf(owner), id));
        }
        if (typeof page.cursor === "number") {
          tx.objectStore("meta").put({ key: "cursor", value: page.cursor, updated_at: new Date().toISOString() });
        }
      });
    },

    /**
     * Trao cache cho lượt đăng nhập `owner`. Cùng người dùng thì giữ dữ liệu; khác, hoặc không rõ của ai,
     * thì xóa sạch trong cùng giao dịch. Trả về true nếu giữ.
     */
    openCache: async function (owner) {
      const idb = await this.open();
      return new Promise((resolve, reject) => {
        const tx = idb.transaction([...CACHE_STORES, "meta"], "readwrite");
        const meta = tx.objectStore("meta");
        const held = meta.get("cache_owner");
        // Before cache_owner existed.
        const cachedUser = meta.get("cached_user_id");
        const boot = meta.get("bootstrap");
        let kept = true;
        boot.onsuccess = () => {
          const user = held.result
            ? _userOf(held.result.value)
            : cachedUser.result?.value || boot.result?.value?.user_id;
          kept = user != null && String(user) === _userOf(owner);
          if (!kept) _emptyCacheInTx(tx);
          else _adoptCountedLists(meta, _userOf(owner));
          meta.put({ key: "cache_owner", value: owner });
        };
        tx.oncomplete = () => resolve(kept);
        tx.onabort = () => reject(tx.error);
      });
    },

    // ==========================================
    // Sync Queue Helpers (event_id, type, payload, client_ts)
    // ==========================================

    currentUserId: function () {
      return _currentUserId();
    },

    // local: fields kept on the device (user_id, count_session_id, retry, correct); never pushed.
    queueSyncEventInTx: function (tx, type, payload, client_ts, eventId, onError, local) {
      var record = buildSyncRecord(type, payload, client_ts, eventId, this.uuid.bind(this));
      Object.assign(record, local || {});
      if (!record.user_id) delete record.user_id;
      queueSyncRecordInTx(tx, record, onError);
      return record;
    },

    /**
     * Thêm sự kiện thao tác người dùng vào hàng chờ offline.
     * @param {string} type 'answer' | 'mood' | 'note_upsert' | 'note_delete'
     * @param {Object} payload Dữ liệu sự kiện
     * @param {string} [client_ts] Timestamp ISO
     * @param {string} [eventId] UUID tuỳ chọn
     */
    enqueueSyncEvent: async function (type, payload, client_ts, eventId, userId) {
      var uid = userId !== undefined ? userId : _currentUserId();
      const db = await this.open();
      return new Promise((resolve, reject) => {
        let settled = false;
        let syncErr = null;
        const fail = (err) => {
          if (settled) return;
          settled = true;
          reject(err || new Error("IndexedDB transaction failed"));
        };
        const tx = db.transaction(["meta", "sync_queue"], "readwrite");
        const record = this.queueSyncEventInTx(
          tx,
          type,
          payload,
          client_ts,
          eventId,
          (err) => { syncErr = err; },
          { user_id: uid }
        );
        tx.oncomplete = () => {
          if (settled) return;
          settled = true;
          resolve(record.event_id);
        };
        tx.onabort = () => fail(syncErr || tx.error);
        tx.onerror = () => fail(syncErr || tx.error);
      });
    },

    /**
     * Lấy toàn bộ sự kiện đang chờ đẩy lên server (lọc theo user hiện tại).
     */
    getPendingSyncEvents: async function (userId) {
      var uid = userId !== undefined ? userId : _currentUserId();
      await _adoptUntagged(this, uid);
      var events = await this.getAll("sync_queue", function (ev) {
        return _belongsToUser(ev, uid);
      });
      events.sort(function (a, b) {
        if (a.seq != null && b.seq != null) return a.seq - b.seq;
        if (a.seq != null) return 1;
        if (b.seq != null) return -1;
        return (a.client_ts || "").localeCompare(b.client_ts || "") ||
          a.event_id.localeCompare(b.event_id);
      });
      return events;
    },

    // Read current records under the write lock so another tab cannot resurrect
    // an acknowledged event or overwrite a concurrent failure archive.
    recordSyncFailures: async function (failures, owner = _currentOwner()) {
      const db = await this.open();
      const currentUid = _userOf(owner);
      return new Promise((resolve, reject) => {
        const tx = db.transaction(["meta", "sync_queue", "sessions"], "readwrite");
        const queue = tx.objectStore("sync_queue");
        const meta = tx.objectStore("meta");
        let retryAt = null;
        tx.oncomplete = () => resolve(retryAt);
        tx.onabort = () => reject(tx.error);

        const archive = meta.get("sync_failed");
        const additions = [];
        const refused = [];
        const valid = failures.filter(failure => failure.event_id != null);
        valid.forEach(({event_id, code, transient}, index) => {
          const request = queue.get(event_id);
          request.onsuccess = () => {
            const event = request.result;
            if (event) {
              const attempts = (event.attempts || 0) + 1;
              if (transient) {
                // Never given up: the user's work waits here until the server takes or refuses it (C20).
                const nextRetryAt = Date.now() + Math.min(2000 * 2 ** (attempts - 1), 60000);
                queue.put({...event, attempts, next_retry_at: nextRetryAt});
                retryAt = Math.min(retryAt ?? Infinity, nextRetryAt);
              } else {
                const entry = {
                  event_id, type: event.type, payload: event.payload, code,
                  at: new Date().toISOString(),
                  reason: "permanent",
                };
                const fUid = event.user_id || currentUid;
                if (fUid) entry.user_id = fUid;
                additions.push(entry);
                queue.delete(event_id);
                refused.push(event);
              }
            }
            // IndexedDB delivers requests in order. Append once for the batch.
            if (index === valid.length - 1 && additions.length) {
              const previous = archive.result?.value || [];
              meta.put({key: "sync_failed", value: previous.concat(additions)});
              _uncountRefused(tx, refused, owner);
            }
          };
        });
      });
    },

    getSyncFailed: async function (userId) {
      var uid = userId !== undefined ? userId : _currentUserId();
      await _adoptUntagged(this, uid);
      var list = await this.getMeta("sync_failed", []);
      if (!Array.isArray(list)) return [];
      return list.filter(function (item) {
        return _belongsToUser(item, uid);
      });
    },

    getPendingAnswerQuestionIds: async function (userId) {
      return pendingAnswerIds(await this.getPendingSyncEvents(userId));
    },

    // From here on the server may hold these events (R14).
    markSyncAttempted: async function (events) {
      const ids = (events || []).filter((ev) => ev.type === "answer").map((ev) => ev.event_id);
      if (ids.length === 0) return;
      const db = await this.open();
      return new Promise((resolve, reject) => {
        const tx = db.transaction("sync_queue", "readwrite");
        const queue = tx.objectStore("sync_queue");
        ids.forEach((id) => {
          const queued = queue.get(id);
          queued.onsuccess = () => {
            if (queued.result) queue.put({ ...queued.result, attempted: true });
          };
        });
        tx.oncomplete = () => resolve();
        tx.onabort = () => reject(tx.error);
      });
    },

    // Remove acknowledgements and check the remaining queue in the same
    // transaction as the schedule writes so another tab cannot enqueue between them.
    removeSyncEvents: async function (eventIds, answerResults, owner = _currentOwner()) {
      if (!Array.isArray(eventIds) || eventIds.length === 0) return;
      var db = await this.open();
      var currentUid = _userOf(owner);
      return new Promise(function (resolve, reject) {
        const stores = answerResults?.size ? ["sync_queue", "meta", "questions"] : ["sync_queue", "meta"];
        var tx = db.transaction(stores, "readwrite");
        var store = tx.objectStore("sync_queue");
        var meta = tx.objectStore("meta");
        const acknowledged = [];
        eventIds.forEach((id, index) => {
          const request = store.get(id);
          request.onsuccess = () => {
            if (request.result) acknowledged.push(request.result);
            if (index === eventIds.length - 1) _countAcknowledged(meta, acknowledged);
          };
          store.delete(id);
        });
        if (answerResults?.size) {
          const held = meta.get("cache_owner");
          const remaining = store.getAll();
          remaining.onsuccess = () => {
            if (held.result && held.result.value !== owner) return;
            const scoped = (remaining.result || []).filter(ev => _belongsToUser(ev, currentUid));
            const pending = pendingAnswerIds(scoped);
            const questions = tx.objectStore("questions");
            for (const [id, result] of answerResults) {
              if (!pending.has(id)) writeAnswerResult(questions, id, result);
            }
          };
        }
        tx.oncomplete = function () { resolve(); };
        tx.onabort = function () { reject(tx.error); };
      });
    },

    // ==========================================
    // Upload Queue Helpers (lưu Blob/File thật khi offline)
    // ==========================================

    /**
     * Thêm tài liệu vào hàng chờ upload offline (lưu File/Blob trực tiếp).
     * @param {Blob|File} fileBlob Đối tượng Blob hoặc File thật
     * @param {number|string} subjectId ID môn học
     * @param {string} filename Tên file
     * @param {string} [sha256] Hash sha256 nếu đã tính trước
     * @param {string} [uploadId] UUID tùy chọn
     */
    enqueueUpload: async function (fileBlob, subjectId, filename, sha256, uploadId, userId) {
      var id = uploadId || this.uuid();
      var uid = userId !== undefined ? userId : _currentUserId();
      var record = {
        upload_id: id,
        subject_id: Number(subjectId),
        filename: filename || (fileBlob && fileBlob.name) || "document.txt",
        file_blob: fileBlob,
        file_size: fileBlob ? fileBlob.size : 0,
        file_type: fileBlob ? fileBlob.type : "",
        sha256: sha256 || null,
        status: "pending", // pending -> uploading -> completed | failed
        created_at: new Date().toISOString()
      };
      if (uid) {
        record.user_id = uid;
      }
      await this.put("upload_queue", record);
      return id;
    },

    /**
     * Lấy danh sách tài liệu đang chờ upload (lọc theo user hiện tại).
     */
    getPendingUploads: async function (userId) {
      var uid = userId !== undefined ? userId : _currentUserId();
      await _adoptUntagged(this, uid);
      return this.getAll("upload_queue", function (up) {
        return _belongsToUser(up, uid);
      });
    },

    /** Đăng xuất: xóa cache và bỏ chủ trong một giao dịch, nên việc đang dở của tài khoản cũ hết ghi được. */
    clearUserCache: async function () {
      const idb = await this.open();
      return new Promise((resolve, reject) => {
        const tx = idb.transaction([...CACHE_STORES, "meta"], "readwrite");
        _emptyCacheInTx(tx);
        tx.objectStore("meta").put({ key: "cache_owner", value: null });
        tx.oncomplete = () => resolve(true);
        tx.onabort = () => reject(tx.error);
      });
    },

    /**
     * Xóa bản ghi upload khi đã gửi thành công hoặc hủy.
     */
    removeUpload: async function (uploadId) {
      return this.delete("upload_queue", uploadId);
    },

    // ==========================================
    // Entity Helpers (Subjects, Documents, Questions, Notes, Jobs)
    // ==========================================

    saveSubjects: async function (subjects, owner = _currentOwner()) {
      return this.putMany("subjects", subjects, owner);
    },

    getSubjects: async function () {
      return this.getAll("subjects");
    },

    saveDocuments: async function (documents, owner = _currentOwner()) {
      return this.putMany("documents", documents, owner);
    },

    getDocuments: async function (subjectId) {
      if (subjectId !== undefined && subjectId !== null && subjectId !== "") {
        return this.getAllByIndex("documents", "subject_id", Number(subjectId));
      }
      return this.getAll("documents");
    },

    applyAnswerResult: async function (questionId, result, owner = _currentOwner()) {
      return _writeCache(this, ["questions"], owner, (tx) =>
        writeAnswerResult(tx.objectStore("questions"), questionId, result));
    },

    saveQuestions: async function (questions, owner = _currentOwner()) {
      return this.putMany("questions", questions, owner);
    },

    getQuestions: async function (subjectId) {
      if (subjectId !== undefined && subjectId !== null && subjectId !== "") {
        return this.getAllByIndex("questions", "subject_id", Number(subjectId));
      }
      return this.getAll("questions");
    },

    // What the person wrote on this device. The server's lists go through takeNotes.
    saveNotes: async function (notes, owner = _currentOwner()) {
      const rows = Array.isArray(notes) ? notes : [];
      if (rows.length === 0) return false;
      return _writeCache(this, ["notes"], owner, (tx) => _putNotes(tx, rows));
    },

    /** Stores the server's list of notes and returns the list to show. `waitingThen`: the queue before it was asked for. */
    takeNotes: async function (rows, waitingThen, owner) {
      let shown = rows;
      await _writeCache(this, ["notes", "sync_queue"], owner, (tx) =>
        _putServerNotes(tx, rows, _userOf(owner), waitingThen, (notes) => { shown = notes; }));
      return shown;
    },

    /** The id to use for a note on screen: the server's as soon as the store has it. */
    currentNoteId: async function (id, clientId) {
      if (!clientId || !isTemporaryNote(id)) return id;
      const rows = await this.getAllByIndex("notes", "client_id", clientId).catch(() => []);
      return rows.map((row) => row.id).filter((other) => !isTemporaryNote(other)).pop() ?? id;
    },

    getNotes: async function (subjectId) {
      if (subjectId !== undefined && subjectId !== null && subjectId !== "") {
        return this.getAllByIndex("notes", "subject_id", Number(subjectId));
      }
      return this.getAll("notes");
    },

    saveJobs: async function (jobs, owner = _currentOwner()) {
      return this.putMany("jobs", jobs, owner);
    },

    getJobs: async function () {
      return this.getAll("jobs");
    },

    saveSessions: async function (sessions, owner = _currentOwner(), askedAt) {
      const rows = Array.isArray(sessions) ? sessions : [];
      return _writeCache(this, ["sessions", "sync_queue"], owner, (tx) => _putServerSessions(tx, rows, _userOf(owner), askedAt));
    },

    getSessions: async function (subjectId) {
      var list;
      if (subjectId !== undefined && subjectId !== null && subjectId !== "") {
        list = await this.getAllByIndex("sessions", "subject_id", Number(subjectId));
      } else {
        list = await this.getAll("sessions");
      }
      list.sort(function (a, b) {
        return Number(a.day_number || 0) - Number(b.day_number || 0);
      });
      return list;
    }
  };

  window.FocusDeckDB = FocusDeckDB;
})(window);
