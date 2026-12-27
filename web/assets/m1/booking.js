"use strict";

const byId = id => document.getElementById(id);
const search = byId("search");
const room = byId("room");
const bookingDate = byId("booking-date");
const startHour = byId("start-hour");
const durationHours = byId("duration-hours");
const timePreview = byId("time-preview");
const roomStage = byId("room-stage");
const seats = byId("seats");
const historyList = byId("history");
const confirmation = byId("confirmation");
const checkIn = byId("check-in");
let checkInReservation = null;
let rebookSourceId = null;
let selectedSeat = null;
let selectedSeatDisplay = "";
let activeSeatQuery = null;
let seatQuerySeq = 0;
let historySeq = 0;
let detailReservationId = null;
let detailSeq = 0;
let reminderSeq = 0;
let writeBusy = false;
const seatDirectory = new Map();
let seatDirectoryAttempt = null;
let rooms = [];
let booted = false;
const format = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai", dateStyle: "short", timeStyle: "short",
});
const seatStatuses = {
  AVAILABLE: "可预约",
  RESERVED: "已预约",
  MAINTENANCE: "维修中",
  UNAVAILABLE: "暂不可约",
};
const statuses = {
  BOOKED: "已预约",
  CANCELLED: "已取消",
  CHECKED_IN: "已签到",
  NO_SHOW: "未签到",
};

function pad2(value) {
  return String(value).padStart(2, "0");
}

function beijingParts(epochMs) {
  const shifted = new Date(epochMs + 8 * 3600 * 1000);
  return {
    year: shifted.getUTCFullYear(),
    month: shifted.getUTCMonth() + 1,
    day: shifted.getUTCDate(),
    hour: shifted.getUTCHours(),
  };
}

function formatDateParts(parts) {
  return `${parts.year}-${pad2(parts.month)}-${pad2(parts.day)}`;
}

function initTimeSelectors() {
  for (let hour = 0; hour < 24; hour += 1) {
    startHour.add(new Option(`${pad2(hour)}:00`, String(hour)));
  }
  const nowParts = beijingParts(Date.now());
  bookingDate.min = formatDateParts(nowParts);

  // Default to the next future Beijing whole hour, duration 2 hours.
  const nextWholeHourUtcMs =
    Date.UTC(nowParts.year, nowParts.month - 1, nowParts.day, nowParts.hour - 8) + 3600 * 1000;
  const defaultParts = beijingParts(nextWholeHourUtcMs);
  bookingDate.value = formatDateParts(defaultParts);
  startHour.value = String(defaultParts.hour);
  durationHours.value = "2";
  updateTimePreview();
}

function computeInterval() {
  if (!bookingDate.value) return null;
  const [year, month, day] = bookingDate.value.split("-").map(Number);
  const hour = Number(startHour.value);
  const hours = Number(durationHours.value);
  if (!year || !month || !day || Number.isNaN(hour) || Number.isNaN(hours)) return null;

  const startUtcMs = Date.UTC(year, month - 1, day, hour - 8);
  const endUtcMs = startUtcMs + hours * 3600 * 1000;
  const startParts = beijingParts(startUtcMs);
  const endParts = beijingParts(endUtcMs);
  const startDateText = formatDateParts(startParts);
  const endDateText = formatDateParts(endParts);
  const startHourText = `${pad2(startParts.hour)}:00`;
  const endHourText = `${pad2(endParts.hour)}:00`;
  const sameDay = startDateText === endDateText;

  return {
    start_at: `${startDateText}T${startHourText}:00+08:00`,
    end_at: `${endDateText}T${endHourText}:00+08:00`,
    display: sameDay
      ? `${startDateText} ${startHourText} 至 ${endHourText}`
      : `${startDateText} ${startHourText} 至 ${endDateText} ${endHourText}`,
  };
}

function times() {
  const interval = computeInterval();
  return interval ? { start_at: interval.start_at, end_at: interval.end_at } : { start_at: "", end_at: "" };
}

function updateTimePreview() {
  const interval = computeInterval();
  timePreview.textContent = interval ? `已选时段：北京时间 ${interval.display}` : "";
}

function currentSeatQuery() {
  if (!room.value || !bookingDate.value) return null;
  const interval = computeInterval();
  if (!interval) return null;
  return {
    roomId: room.value,
    date: bookingDate.value,
    startHour: startHour.value,
    duration: durationHours.value,
    start_at: interval.start_at,
    end_at: interval.end_at,
    powerOnly: byId("power-only").checked,
  };
}

function sameSeatQuery(left, right) {
  return Boolean(left && right) &&
    left.roomId === right.roomId && left.date === right.date &&
    left.startHour === right.startHour && left.duration === right.duration &&
    left.start_at === right.start_at && left.end_at === right.end_at &&
    left.powerOnly === right.powerOnly;
}

function queryIsFuture(query) {
  const start = Date.parse(query.start_at);
  return Number.isFinite(start) && start > Date.now();
}

function extractErrorMessage(data, fallback, status) {
  if (data && typeof data === "object") {
    if (typeof data.detail === "string" && data.detail) return data.detail;
    if (data.detail && typeof data.detail === "object" && typeof data.detail.message === "string" && data.detail.message) {
      return data.detail.message;
    }
    if (typeof data.message === "string" && data.message) return data.message;
  }
  return status === 401 ? "请先登录" : fallback;
}

function renderStatus(element, text, needsLogin = false) {
  element.textContent = text;
  if (needsLogin) {
    const link = document.createElement("a");
    link.href = "/m2/login";
    link.textContent = "前往登录";
    element.append(" ", link);
  }
}

async function request(path, options) {
  let response;
  try {
    response = await fetch(`/m1${path}`, { cache: "no-store", ...options });
  } catch (_) {
    const error = new Error("暂时无法连接服务。");
    error.networkError = true;
    throw error;
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(extractErrorMessage(data, "请求失败，请检查输入。", response.status));
    error.status = response.status;
    throw error;
  }
  return data;
}

async function update(button, status, action, writing = false) {
  if (button && button.disabled) return;
  if (button) button.disabled = true;
  status.textContent = "处理中…";
  try {
    const message = await action();
    if (typeof message === "string") status.textContent = message;
  } catch (error) {
    const needsLogin = error.status === 401;
    const resultUnknown = writing && !needsLogin && (error.networkError || error.status >= 500);
    const text = resultUnknown ? "操作结果暂未确认。" : error.message;
    renderStatus(status, text, needsLogin);
  } finally {
    if (button) button.disabled = false;
  }
}

function addAction(item, label, handler) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.addEventListener("click", () => handler(button));
  item.append(" ", button);
}

function roomNameFor(roomId) {
  const match = rooms.find(entry => String(entry.id) === String(roomId));
  return match && typeof match.name === "string" ? match.name : "";
}

function seatInRoomDisplay(roomId, label) {
  const name = roomNameFor(roomId);
  return name ? `${name} · ${label} 号座位` : `${label} 号座位`;
}

function seatDisplayById(seatId) {
  const info = seatDirectory.get(seatId);
  if (info) return info.display;
  if (!Number.isSafeInteger(seatId) || seatId <= 0) return "座位编号未知（位置暂不可用）";
  return `座位编号 ${seatId}（位置暂不可用）`;
}

function clearSeatSelection() {
  selectedSeat = null;
  selectedSeatDisplay = "";
  rebookSourceId = null;
  for (const card of seats.querySelectorAll(".seat-card.is-selected")) {
    card.classList.remove("is-selected");
    card.setAttribute("aria-pressed", "false");
  }
}

function selectSeat(id, display = "", cardButton = null, sourceReservationId = null) {
  clearSeatSelection();
  selectedSeat = id;
  selectedSeatDisplay = display || seatDisplayById(id);
  rebookSourceId = sourceReservationId;
  if (cardButton) {
    cardButton.classList.add("is-selected");
    cardButton.setAttribute("aria-pressed", "true");
  }
  refreshSummary();
  confirmation.hidden = false;
  confirmation.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function refreshSummary() {
  const interval = computeInterval();
  const seatTitle = selectedSeatDisplay || seatDisplayById(selectedSeat);
  const rangeText = interval ? interval.display : "请选择有效日期与整点";
  const action = rebookSourceId === null ? "预约" : "再次预约该座位";
  byId("summary").textContent = `${action}：${seatTitle}，北京时间 ${rangeText}`;
}

function beginRebook(record) {
  const info = seatDirectory.get(record.seat_id) || null;
  const targetRoomId = info ? String(info.roomId) : "";
  const accessible = Boolean(targetRoomId)
    && rooms.some(entry => String(entry.id) === targetRoomId);
  if (accessible && String(room.value) === targetRoomId) {
    onRoomChange();
    updateTimePreview();
  } else {
    seatQuerySeq += 1;
    activeSeatQuery = null;
    clearSeatGrid();
    byId("power-only").checked = false;
    if (accessible) {
      room.value = targetRoomId;
      onRoomChange();
      byId("search-status").textContent =
        `已切换到原预约教室 ${info.roomName}，请重新查询该教室座位。`;
    } else {
      room.value = "";
      onRoomChange();
      byId("search-status").textContent = info
        ? `原预约教室 ${info.roomName} 当前不在可选教室中，将按原预约记录继续：${info.display}。`
        : `无法确认原预约所在教室，将按原预约记录继续：${seatDisplayById(record.seat_id)}。`;
    }
    updateTimePreview();
  }
  selectSeat(record.seat_id, seatDisplayById(record.seat_id), null, record.id);
  bookingDate.focus();
}

function clearSeatGrid() {
  seats.replaceChildren();
  roomStage.hidden = true;
}

function invalidateSeatResults(message = "搜索条件已更新，请重新查询。") {
  seatQuerySeq += 1;
  activeSeatQuery = null;
  clearSeatGrid();
  byId("search-status").textContent = message;
}

function takeSeatQueryForRefresh() {
  const query = activeSeatQuery;
  seatQuerySeq += 1;
  activeSeatQuery = null;
  clearSeatGrid();
  byId("search-status").textContent = "";
  return query;
}

async function fetchSeatResults(query) {
  const queryString = new URLSearchParams({
    start_at: query.start_at,
    end_at: query.end_at,
    power_only: String(query.powerOnly),
  });
  const results = await request(`/rooms/${encodeURIComponent(query.roomId)}/seats?${queryString}`);
  if (!Array.isArray(results)) throw new Error("座位查询结果格式无效，请重新查询。");
  return results;
}

function renderSeatResults(query, results) {
  clearSeatGrid();
  roomStage.hidden = results.length === 0;
  for (const seat of results) {
    const item = document.createElement("li");
    item.dataset.status = seat.status;

    const card = document.createElement("button");
    card.type = "button";
    card.className = "seat-card";
    card.disabled = seat.status !== "AVAILABLE";
    card.setAttribute("aria-pressed", "false");

    const labelEl = document.createElement("span");
    labelEl.className = "seat-label";
    labelEl.textContent = seat.has_power ? `${seat.label} ⚡` : seat.label;

    const metaEl = document.createElement("span");
    metaEl.className = "seat-meta";
    const locationText = seat.location || "常规区域";
    metaEl.textContent = `${locationText} · ${seat.has_power ? "有插座" : "无插座"}`;

    const badgeEl = document.createElement("span");
    badgeEl.className = "seat-badge";
    badgeEl.textContent = seatStatuses[seat.status] ?? seat.status;

    card.append(labelEl, metaEl, badgeEl);
    if (seat.status === "AVAILABLE") {
      const display = seatInRoomDisplay(query.roomId, seat.label);
      card.addEventListener("click", () => selectSeat(seat.id, display, card));
    }
    item.append(card);
    seats.append(item);
  }
  activeSeatQuery = query;
  const available = results.filter(seat => seat.status === "AVAILABLE").length;
  if (!results.length) return "没有符合条件的座位。";
  return query.powerOnly
    ? `符合筛选条件 ${results.length} 个，可预约 ${available} 个。`
    : `共 ${results.length} 个座位，${available} 个可预约。`;
}

async function refreshSeatResultsAfterWrite(query) {
  if (!query) return null;
  const current = currentSeatQuery();
  if (!current || !sameSeatQuery(current, query)) {
    byId("search-status").textContent = "搜索条件已更新，请重新查询。";
    return null;
  }
  if (!queryIsFuture(query)) {
    byId("search-status").textContent = "所选时段已失效，请重新选择并查询。";
    return null;
  }
  const seq = ++seatQuerySeq;
  byId("search-status").textContent = "正在刷新座位余量…";
  try {
    const results = await fetchSeatResults(query);
    if (seq !== seatQuerySeq) return null;
    const latest = currentSeatQuery();
    if (!latest || !sameSeatQuery(latest, query)) {
      byId("search-status").textContent = "搜索条件已更新，请重新查询。";
      return null;
    }
    const summary = renderSeatResults(query, results);
    byId("search-status").textContent = summary;
    return summary;
  } catch (error) {
    if (seq !== seatQuerySeq) return null;
    const detail = /[。！？.!?]$/.test(error.message) ? error.message : `${error.message}。`;
    byId("search-status").textContent = `座位余量刷新失败：${detail}请重新点击“查询座位”。`;
    return null;
  }
}

function onRoomChange() {
  const option = room.selectedOptions[0];
  byId("repair-link").href = option
    ? `/m1/repair?${new URLSearchParams({ room_id: option.value })}` : "/m1/repair";
  byId("capacity").textContent = option && option.dataset.capacity
    ? `可容纳 ${option.dataset.capacity} 人` : "";
}

function onSearchInput(event) {
  updateTimePreview();
  invalidateSeatResults();
  if (event.target === room || event.target === byId("power-only")) {
    clearSeatSelection();
    confirmation.hidden = true;
  }
  if (!confirmation.hidden) refreshSummary();
}

function onSearchChange() {
  updateTimePreview();
  invalidateSeatResults();
  if (!confirmation.hidden) refreshSummary();
}

function onSearchSubmit(event) {
  event.preventDefault();
  const button = event.submitter || search.querySelector('button[type="submit"]');
  if (button && button.disabled) return;
  clearSeatGrid();
  clearSeatSelection();
  confirmation.hidden = true;
  activeSeatQuery = null;
  seatQuerySeq += 1;
  const query = currentSeatQuery();
  const status = byId("search-status");
  if (!query) {
    status.textContent = "请选择有效的教室、日期和时段。";
    return;
  }
  update(button, status, async () => {
    const seq = ++seatQuerySeq;
    status.textContent = "正在查询座位…";
    let results;
    try {
      results = await fetchSeatResults(query);
    } catch (error) {
      if (seq !== seatQuerySeq) return undefined;
      throw error;
    }
    if (seq !== seatQuerySeq) return undefined;
    const latest = currentSeatQuery();
    if (!latest || !sameSeatQuery(latest, query)) return "搜索条件已更新，请重新查询。";
    return renderSeatResults(query, results);
  });
}

async function onConfirmSubmit(event) {
  event.preventDefault();
  if (!bookingDate.reportValidity() || writeBusy) return;
  const sourceReservationId = rebookSourceId;
  const payload = sourceReservationId === null
    ? { seat_id: selectedSeat, ...times() }
    : times();
  writeBusy = true;
  try {
    await update(event.submitter, byId("booking-status"), async () => {
      const path = sourceReservationId === null
        ? "/reservations"
        : `/reservations/${sourceReservationId}/rebook`;
      const booking = await request(path, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
      });
      const successText = sourceReservationId === null
        ? `预约成功，编号 ${booking.id}。可在「我的预约」查询。`
        : `再约成功，新预约编号 ${booking.id}。`;
      const bookingStatus = byId("booking-status");
      bookingStatus.textContent = successText;
      confirmation.hidden = true;
      clearSeatSelection();
      const queryToRefresh = takeSeatQueryForRefresh();
      const detailRefresh = detailReservationId === null
        ? Promise.resolve(null) : refreshDisplayedDetail();
      const historyRefresh = (async () => {
        try {
          const summary = await loadHistory();
          if (summary !== null) byId("history-status").textContent = summary;
        } catch (error) {
          renderStatus(
            byId("history-status"),
            `${successText} 历史列表刷新失败：${error.message}。请点击“查询与刷新”重试。`,
            error.status === 401,
          );
        }
      })();
      await Promise.all([
        historyRefresh,
        loadReminders(),
        refreshSeatResultsAfterWrite(queryToRefresh),
        detailRefresh,
      ]);
      return successText;
    }, true);
  } finally {
    writeBusy = false;
  }
}

async function onCheckInSubmit(event) {
  event.preventDefault();
  if (writeBusy) return;
  const identifier = checkInReservation;
  const payload = { room_id: Number(byId("check-in-room").value), code: byId("check-in-code").value };
  writeBusy = true;
  try {
    await update(event.submitter, byId("check-in-status"), async () => {
      const record = await request(`/reservations/${identifier}/check-in`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
      });
      checkIn.hidden = true;
      byId("check-in-code").value = "";
      detailReservationId = record.id;
      const successText = `签到成功，预约编号 ${record.id}。`;
      byId("check-in-status").textContent = successText;
      const detailRefresh = refreshDisplayedDetail();
      let historyFailure = null;
      try {
        const summary = await loadHistory();
        if (summary !== null) byId("history-status").textContent = summary;
      } catch (error) {
        historyFailure = error;
      }
      await Promise.all([loadReminders(), detailRefresh]);
      if (historyFailure) {
        renderStatus(
          byId("history-status"),
          `签到已成功（预约 ${record.id}），但历史列表刷新失败：${historyFailure.message}。请点击“查询与刷新”重试。`,
          historyFailure.status === 401,
        );
      }
      return successText;
    }, true);
  } finally {
    writeBusy = false;
  }
}

function onRefreshClick(event) {
  update(event.currentTarget, byId("history-status"), async () => {
    const [summary] = await Promise.all([loadHistory(), loadReminders(), refreshDisplayedDetail()]);
    return summary === null ? "预约记录已更新。" : summary;
  });
}

function describe(record) {
  return `预约 ${record.id} · ${seatDisplayById(record.seat_id)} · ${format.format(new Date(record.start_at))} 至 ${format.format(new Date(record.end_at))} · ${statuses[record.status] ?? record.status}`;
}

function renderReservationDetail(detail, events) {
  const history = byId("status-history");
  history.replaceChildren();
  for (const entry of events) {
    const entryItem = document.createElement("li");
    entryItem.textContent = `${format.format(new Date(entry.changed_at))} · ${statuses[entry.status]} · ${entry.source_module} 预约 ${entry.source_id}`;
    history.append(entryItem);
  }
  byId("detail").textContent = describe(detail);
}

async function fetchReservationDetail(id) {
  const path = `/reservations/${id}`;
  const [detail, events] = await Promise.all([request(path), request(`${path}/history`)]);
  if (!detail || String(detail.id) !== String(id)) throw new Error("预约详情响应与当前记录不一致。");
  if (!Array.isArray(events)) throw new Error("预约状态历史格式异常。");
  return { detail, events };
}

async function showReservationDetail(id, button) {
  if (button && button.disabled) return null;
  const seq = ++detailSeq;
  detailReservationId = id;
  if (button) button.disabled = true;
  const detailElement = byId("detail");
  detailElement.textContent = "正在加载预约详情…";
  byId("status-history").replaceChildren();
  try {
    const result = await fetchReservationDetail(id);
    if (seq !== detailSeq) return null;
    renderReservationDetail(result.detail, result.events);
    return result.detail;
  } catch (error) {
    if (seq !== detailSeq) return null;
    renderStatus(
      detailElement,
      `预约 ${id} 详情加载失败：${error.message}。请重新点击“查看详情”重试。`,
      error.status === 401,
    );
    return null;
  } finally {
    if (button) button.disabled = false;
  }
}

async function refreshDisplayedDetail() {
  const id = detailReservationId;
  if (id === null) return null;
  const seq = ++detailSeq;
  const detailElement = byId("detail");
  detailElement.textContent = "正在刷新预约详情…";
  byId("status-history").replaceChildren();
  try {
    const result = await fetchReservationDetail(id);
    if (seq !== detailSeq || detailReservationId !== id) return null;
    renderReservationDetail(result.detail, result.events);
    return result.detail;
  } catch (error) {
    if (seq !== detailSeq || detailReservationId !== id) return null;
    renderStatus(
      detailElement,
      `预约 ${id} 详情刷新失败：${error.message}。请点击“查询与刷新”重试。`,
      error.status === 401,
    );
    return null;
  }
}

async function ensureSeatDirectory() {
  if (!seatDirectoryAttempt) {
    seatDirectoryAttempt = (async () => {
      try {
        const response = await fetch("/d/spaces/seats", { credentials: "same-origin", cache: "no-store" });
        if (!response.ok) return;
        const payload = await response.json().catch(() => null);
        if (!payload || !Array.isArray(payload.items)) return;
        for (const seat of payload.items) {
          if (!seat || !Number.isSafeInteger(seat.id) || seat.id <= 0) continue;
          if (!Number.isSafeInteger(seat.room_id) || seat.room_id <= 0) continue;
          if (typeof seat.room_name !== "string" || !seat.room_name) continue;
          if (typeof seat.label !== "string" || !seat.label) continue;
          seatDirectory.set(seat.id, {
            roomId: seat.room_id,
            roomName: seat.room_name,
            label: seat.label,
            display: `${seat.room_name} · ${seat.label} 号座位`,
          });
        }
      } catch (_) {
        // 目录不可用时仍保留历史记录，显示座位编号占位。
      }
    })();
  }
  await seatDirectoryAttempt;
}

async function loadHistory() {
  const seq = ++historySeq;
  historyList.replaceChildren();
  const records = await request("/reservations");
  if (!Array.isArray(records)) throw new Error("预约记录格式异常。");
  if (records.length) await ensureSeatDirectory();
  if (seq !== historySeq) return null;
  for (const record of records) {
    const item = document.createElement("li");
    item.textContent = describe(record);
    addAction(item, "查看详情", button => showReservationDetail(record.id, button));
    const start = Date.parse(record.start_at);
    const now = Date.now();
    if (record.status !== "BOOKED" || start <= now) {
      addAction(item, "再约此座位", () => beginRebook(record));
    }
    if (record.status === "BOOKED" && start <= now && now < start + 15 * 60 * 1000) {
      addAction(item, "签到", () => {
        checkInReservation = record.id;
        byId("check-in-title").textContent = `预约 ${record.id} · ${seatDisplayById(record.seat_id)}`;
        byId("check-in-code").value = "";
        byId("check-in-status").textContent = "";
        checkIn.hidden = false;
        byId("check-in-code").focus();
      });
    }
    if (record.status === "BOOKED" && start > now) {
      addAction(item, "取消预约", async button => {
        if (writeBusy) return;
        if (!window.confirm(`取消预约 ${record.id}？`)) return;
        writeBusy = true;
        const historyStatus = byId("history-status");
        try {
          await update(button, historyStatus, async () => {
            await request(`/reservations/${record.id}/cancel`, { method: "POST" });
            const successText = `取消成功，预约编号 ${record.id}。`;
            historyStatus.textContent = successText;
            byId("booking-status").textContent = "";
            const queryToRefresh = takeSeatQueryForRefresh();
            const detailRefresh = detailReservationId === record.id
              ? refreshDisplayedDetail() : Promise.resolve(null);
            let finalText = successText;
            try {
              const summary = await loadHistory();
              if (summary !== null) {
                historyStatus.textContent = summary;
                finalText = `${successText} ${summary}`;
              }
            } catch (error) {
              finalText = `${successText} 历史列表刷新失败：${error.message}。请点击“查询与刷新”重试。`;
            }
            await Promise.all([
              loadReminders(),
              refreshSeatResultsAfterWrite(queryToRefresh),
              detailRefresh,
            ]);
            return finalText;
          }, true);
        } finally {
          writeBusy = false;
        }
      });
    }
    historyList.append(item);
  }
  return records.length ? `共 ${records.length} 条预约。` : "暂无预约记录。";
}

async function refreshHistoryOnTimer() {
  if (writeBusy) return;
  try {
    const summary = await loadHistory();
    if (summary !== null) byId("history-status").textContent = summary;
  } catch (error) {
    const needsLogin = error.status === 401;
    renderStatus(
      byId("history-status"),
      needsLogin ? error.message : `无法刷新预约记录：${error.message}`,
      needsLogin,
    );
  }
}

async function loadReminders() {
  const seq = ++reminderSeq;
  const list = byId("reminders");
  list.replaceChildren();
  try {
    const entries = await request("/reservation-reminders");
    if (seq !== reminderSeq) return false;
    const messages = {
      UPCOMING: "即将开始，请按时签到",
      CHECK_IN_DUE: "尚未签到，请尽快签到",
      NO_SHOW: "超时未签到，座位已释放",
    };
    for (const entry of entries) {
      const item = document.createElement("li");
      item.textContent = `预约 ${entry.reservation_id} · ${messages[entry.kind]}`;
      list.append(item);
      notifyReminder(entry, messages[entry.kind]);
    }
    byId("reminders-status").textContent = "";
    return true;
  } catch (error) {
    if (seq !== reminderSeq) return false;
    const needsLogin = error.status === 401;
    renderStatus(
      byId("reminders-status"),
      needsLogin ? error.message : `无法刷新预约提醒：${error.message}`,
      needsLogin,
    );
    return false;
  }
}

const notifiedReminderKeys = new Set();

function notifyReminder(entry, message) {
  if (typeof Notification === "undefined" || Notification.permission !== "granted") return;
  const key = `campus-seat-reminder:${entry.reservation_id}:${entry.kind}`;
  try {
    if (localStorage.getItem(key)) {
      notifiedReminderKeys.add(key);
      return;
    }
  } catch {
    // The in-memory set still prevents duplicates while this page remains open.
  }
  if (notifiedReminderKeys.has(key)) return;
  notifiedReminderKeys.add(key);
  try {
    new Notification("自习座位预约提醒", {
      body: `预约 ${entry.reservation_id} · ${message}`,
      tag: key,
      renotify: false,
    });
  } catch {
    notifiedReminderKeys.delete(key);
    return;
  }
  try {
    localStorage.setItem(key, "1");
  } catch {
    // Some browser privacy settings disable local storage.
  }
}

function setupDesktopReminders() {
  const desktopReminderButton = byId("enable-desktop-reminders");
  if (typeof Notification !== "undefined" && Notification.permission === "granted") {
    desktopReminderButton.textContent = "浏览器桌面提醒已开启";
    desktopReminderButton.disabled = true;
  }
  desktopReminderButton.addEventListener("click", async () => {
    const status = byId("reminders-permission-status");
    if (typeof Notification === "undefined") {
      status.textContent = "此浏览器不支持桌面提醒，页面内提醒仍可使用。";
      return;
    }
    try {
      const permission = Notification.permission === "granted"
        ? "granted"
        : await Notification.requestPermission();
      if (permission === "granted") {
        status.textContent = "浏览器桌面提醒已开启。";
        desktopReminderButton.textContent = "浏览器桌面提醒已开启";
        desktopReminderButton.disabled = true;
        await loadReminders();
      } else {
        status.textContent = "未开启浏览器桌面提醒，页面内提醒仍可使用。";
      }
    } catch {
      status.textContent = "无法开启浏览器桌面提醒，页面内提醒仍可使用。";
    }
  });
}

function initBookingPage() {
  initTimeSelectors();
  room.addEventListener("change", onRoomChange);
  search.addEventListener("input", onSearchInput);
  search.addEventListener("change", onSearchChange);
  search.addEventListener("submit", onSearchSubmit);
  confirmation.addEventListener("submit", onConfirmSubmit);
  byId("dismiss").addEventListener("click", () => {
    clearSeatSelection();
    confirmation.hidden = true;
  });
  checkIn.addEventListener("submit", onCheckInSubmit);
  byId("dismiss-check-in").addEventListener("click", () => {
    checkIn.hidden = true;
    byId("check-in-code").value = "";
  });
  byId("refresh").addEventListener("click", onRefreshClick);
  setupDesktopReminders();

  update(search.querySelector('button[type="submit"]'), byId("search-status"), async () => {
    const entries = await request("/rooms");
    rooms = Array.isArray(entries) ? entries : [];
    byId("check-in-room").add(new Option("请选择教室", ""));
    for (const entry of rooms) {
      const option = new Option(entry.name, entry.id);
      option.dataset.capacity = entry.capacity;
      room.add(option);
      byId("check-in-room").add(new Option(entry.name, entry.id));
    }
    room.dispatchEvent(new Event("change"));
    return rooms.length ? "" : "暂无启用的房间。";
  });
  void loadReminders();
  void refreshHistoryOnTimer();
  setInterval(() => {
    if (writeBusy) return;
    void loadReminders();
    void refreshHistoryOnTimer();
  }, 60_000);
}

const siteShell = typeof window !== "undefined" ? window.SiteShell : null;
if (siteShell && typeof siteShell.whenAuthorized === "function") {
  siteShell.whenAuthorized().then(identity => {
    if (!identity || booted) return;
    booted = true;
    initBookingPage();
  });
} else if (typeof window !== "undefined") {
  byId("search-status").textContent = "正在确认登录状态…";
}
