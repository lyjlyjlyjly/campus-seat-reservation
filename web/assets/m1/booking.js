"use strict";

const byId = id => document.getElementById(id);
const search = byId("search");
const room = byId("room");
const seats = byId("seats");
const historyList = byId("history");
const confirmation = byId("confirmation");
const checkIn = byId("check-in");
let checkInReservation = null;
const format = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai", dateStyle: "short", timeStyle: "short",
});
const seatStatuses = { AVAILABLE: "可预约", RESERVED: "已预约", MAINTENANCE: "维修中", UNAVAILABLE: "暂不可约" };
const statuses = { BOOKED: "已预约", CANCELLED: "已取消", CHECKED_IN: "已签到", NO_SHOW: "未签到" };
let selectedSeat = null;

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
  const response = await fetch(`/m1${path}`, { cache: "no-store", ...options });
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
    const text = writing && !needsLogin
      ? `${error.message}。请先刷新「我的预约」核对，再决定是否重试。`
      : error.message;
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

function times() {
  return {
    start_at: `${byId("start").value}:00+08:00`,
    end_at: `${byId("end").value}:00+08:00`,
  };
}

function selectSeat(id) {
  selectedSeat = id;
  refreshSummary();
  confirmation.hidden = false;
  byId("start").focus();
}

function refreshSummary() {
  byId("summary").textContent =
    `座位 ${selectedSeat}，北京时间 ${byId("start").value} 至 ${byId("end").value}`;
}

room.addEventListener("change", () => {
  const option = room.selectedOptions[0];
  byId("repair-link").href = option
    ? `/m1/repair?${new URLSearchParams({ room_id: option.value })}` : "/m1/repair";
  byId("capacity").textContent = option ? `房间容量：${option.dataset.capacity}` : "";
});

search.addEventListener("input", event => {
  seats.replaceChildren();
  if (event.target === room || event.target === byId("power-only")) confirmation.hidden = true;
  if (!confirmation.hidden) refreshSummary();
});

search.addEventListener("submit", event => {
  event.preventDefault();
  seats.replaceChildren();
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
    for (const seat of results) {
      const item = document.createElement("li");
      item.dataset.status = seat.status;
      const location = seat.location ? ` · ${seat.location}` : "";
      item.textContent = `${seat.label}${location} · ${seat.has_power ? "有插座" : "无插座"} · ${seatStatuses[seat.status]}`;
      if (seat.status === "AVAILABLE") {
        addAction(item, "选择", () => selectSeat(seat.id));
      }
      seats.append(item);
    }
    const available = results.filter(seat => seat.status === "AVAILABLE").length;
    return results.length ? `共 ${results.length} 个座位，${available} 个可预约。` : "没有符合条件的座位。";
  });
});

confirmation.addEventListener("submit", event => {
  event.preventDefault();
  if (!byId("start").reportValidity() || !byId("end").reportValidity()) return;
  const payload = { seat_id: selectedSeat, ...times() };
  update(event.submitter, byId("booking-status"), async () => {
    const booking = await request("/reservations", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    });
    confirmation.hidden = true;
    seats.replaceChildren();
    return `预约成功，编号 ${booking.id}。可在「我的预约」查询。`;
  }, true);
});

byId("dismiss").addEventListener("click", () => { confirmation.hidden = true; });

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
        const item = document.createElement("li");
        item.textContent = `${format.format(new Date(entry.changed_at))} · ${statuses[entry.status]} · ${entry.source_module} 预约 ${entry.source_id}`;
        history.append(item);
      }
      return describe(detail);
    }));
    addAction(item, "再约此座位", () => {
      byId("start").value = "";
      byId("end").value = "";
      selectSeat(record.seat_id);
    });
    const start = Date.parse(record.start_at);
    const now = Date.now();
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

update(search.querySelector("button"), byId("search-status"), async () => {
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
