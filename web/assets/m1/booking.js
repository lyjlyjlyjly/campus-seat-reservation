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
let selectedSeat = null;
let selectedSeatLabel = "";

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
  button.disabled = true;
  status.textContent = "处理中…";
  try {
    status.textContent = await action();
  } catch (error) {
    const needsLogin = error.status === 401;
    const resultUnknown = writing && !needsLogin && (error.networkError || error.status >= 500);
    const text = resultUnknown ? "操作结果暂未确认。" : error.message;
    renderStatus(status, text, needsLogin);
  } finally {
    button.disabled = false;
  }
}

function addAction(item, label, handler) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.addEventListener("click", () => handler(button));
  item.append(" ", button);
}

function clearSeatSelection() {
  selectedSeat = null;
  selectedSeatLabel = "";
  rebookSourceId = null;
  for (const card of seats.querySelectorAll(".seat-card.is-selected")) {
    card.classList.remove("is-selected");
    card.setAttribute("aria-pressed", "false");
  }
}

function selectSeat(id, label = "", cardButton = null, sourceReservationId = null) {
  clearSeatSelection();
  selectedSeat = id;
  selectedSeatLabel = label || String(id);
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
  const seatTitle = selectedSeatLabel && selectedSeatLabel !== String(selectedSeat)
    ? `座位 ${selectedSeatLabel}（编号 ${selectedSeat}）`
    : `座位 ${selectedSeat}`;
  const rangeText = interval ? interval.display : "请选择有效日期与整点";
  const action = rebookSourceId === null ? "预约" : `再约预约 ${rebookSourceId}`;
  byId("summary").textContent = `${action}：${seatTitle}，北京时间 ${rangeText}`;
}

function clearSeatGrid() {
  seats.replaceChildren();
  roomStage.hidden = true;
}

room.addEventListener("change", () => {
  const option = room.selectedOptions[0];
  byId("repair-link").href = option
    ? `/m1/repair?${new URLSearchParams({ room_id: option.value })}` : "/m1/repair";
  byId("capacity").textContent = option ? `房间容量：${option.dataset.capacity} 座` : "";
});

search.addEventListener("input", event => {
  updateTimePreview();
  clearSeatGrid();
  if (event.target === room || event.target === byId("power-only")) {
    clearSeatSelection();
    confirmation.hidden = true;
  }
  if (!confirmation.hidden) refreshSummary();
});

search.addEventListener("change", () => {
  updateTimePreview();
  if (!confirmation.hidden) refreshSummary();
});

search.addEventListener("submit", event => {
  event.preventDefault();
  clearSeatGrid();
  clearSeatSelection();
  confirmation.hidden = true;
  update(event.submitter, byId("search-status"), async () => {
    const roomId = room.value;
    const powerOnly = byId("power-only").checked;
    const values = times();
    const query = new URLSearchParams({ ...values, power_only: powerOnly });
    const results = await request(`/rooms/${roomId}/seats?${query}`);
    if (room.value !== roomId || times().start_at !== values.start_at ||
        times().end_at !== values.end_at || byId("power-only").checked !== powerOnly) {
      return "搜索条件已更新，请重新查询。";
    }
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
        card.addEventListener("click", () => selectSeat(seat.id, seat.label, card));
      }
      item.append(card);
      seats.append(item);
    }
    const available = results.filter(seat => seat.status === "AVAILABLE").length;
    return results.length
      ? `共 ${results.length} 个座位，${available} 个可预约。`
      : "没有符合条件的座位。";
  });
});

confirmation.addEventListener("submit", event => {
  event.preventDefault();
  if (!bookingDate.reportValidity()) return;
  const sourceReservationId = rebookSourceId;
  const payload = sourceReservationId === null
    ? { seat_id: selectedSeat, ...times() }
    : times();
  update(event.submitter, byId("booking-status"), async () => {
    const path = sourceReservationId === null
      ? "/reservations"
      : `/reservations/${sourceReservationId}/rebook`;
    const booking = await request(path, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    });
    confirmation.hidden = true;
    clearSeatSelection();
    clearSeatGrid();
    if (sourceReservationId !== null) {
      try {
        byId("history-status").textContent = await loadHistory();
      } catch (error) {
        byId("history-status").textContent = `再约已成功（编号 ${booking.id}），但历史刷新失败：${error.message}`;
      }
      return `再约成功，新预约编号 ${booking.id}。`;
    }
    return `预约成功，编号 ${booking.id}。可在「我的预约」查询。`;
  }, true);
});

byId("dismiss").addEventListener("click", () => {
  clearSeatSelection();
  confirmation.hidden = true;
});

function describe(record) {
  return `预约 ${record.id} · 座位 ${record.seat_id} · ${format.format(new Date(record.start_at))} 至 ${format.format(new Date(record.end_at))} · ${statuses[record.status] ?? record.status}`;
}

checkIn.addEventListener("submit", event => {
  event.preventDefault();
  const identifier = checkInReservation;
  const payload = { room_id: Number(byId("check-in-room").value), code: byId("check-in-code").value };
  update(event.submitter, byId("check-in-status"), async () => {
    const record = await request(`/reservations/${identifier}/check-in`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    });
    checkIn.hidden = true;
    byId("check-in-code").value = "";
    byId("detail").textContent = describe(record);
    await loadReminders();
    return "签到成功。刷新列表可查看最新状态。";
  }, true);
});

byId("dismiss-check-in").addEventListener("click", () => {
  checkIn.hidden = true;
  byId("check-in-code").value = "";
});

async function loadReminders() {
  const list = byId("reminders");
  list.replaceChildren();
  try {
    const entries = await request("/reservation-reminders");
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
  } catch (error) {
    const needsLogin = error.status === 401;
    renderStatus(
      byId("reminders-status"),
      needsLogin ? error.message : `无法刷新预约提醒：${error.message}`,
      needsLogin,
    );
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

async function loadHistory() {
  historyList.replaceChildren();
  byId("detail").textContent = "";
  byId("status-history").replaceChildren();
  const records = await request("/reservations");
  for (const record of records) {
    const item = document.createElement("li");
    item.textContent = describe(record);
    addAction(item, "查看详情", button => update(button, byId("detail"), async () => {
      const history = byId("status-history");
      history.replaceChildren();
      const path = `/reservations/${record.id}`;
      const [detail, events] = await Promise.all([request(path), request(`${path}/history`)]);
      for (const entry of events) {
        const entryItem = document.createElement("li");
        entryItem.textContent = `${format.format(new Date(entry.changed_at))} · ${statuses[entry.status]} · ${entry.source_module} 预约 ${entry.source_id}`;
        history.append(entryItem);
      }
      return describe(detail);
    }));
    const start = Date.parse(record.start_at);
    const now = Date.now();
    if (record.status !== "BOOKED" || start <= now) {
      addAction(item, "再约此座位", () => {
        selectSeat(record.seat_id, "", null, record.id);
        bookingDate.focus();
      });
    }
    if (record.status === "BOOKED" && start <= now && now < start + 15 * 60 * 1000) {
      addAction(item, "签到", () => {
        checkInReservation = record.id;
        byId("check-in-title").textContent = `预约 ${record.id} · 座位 ${record.seat_id}`;
        byId("check-in-code").value = "";
        byId("check-in-status").textContent = "";
        checkIn.hidden = false;
        byId("check-in-code").focus();
      });
    }
    if (record.status === "BOOKED" && start > now) {
      addAction(item, "取消预约", button => {
        if (window.confirm(`取消预约 ${record.id}？`)) {
          update(button, byId("history-status"), async () => {
            await request(`/reservations/${record.id}/cancel`, { method: "POST" });
            item.textContent = `预约 ${record.id} 已取消。刷新列表可查看详情。`;
            await loadReminders();
            return "取消成功。";
          }, true);
        }
      });
    }
    historyList.append(item);
  }
  return records.length ? `共 ${records.length} 条预约。` : "暂无预约记录。";
}

byId("refresh").addEventListener("click", event => {
  update(event.currentTarget, byId("history-status"), loadHistory);
  void loadReminders();
});

initTimeSelectors();

void loadReminders();
setInterval(() => { void loadReminders(); }, 60_000);

update(search.querySelector('button[type="submit"]'), byId("search-status"), async () => {
  const rooms = await request("/rooms");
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
