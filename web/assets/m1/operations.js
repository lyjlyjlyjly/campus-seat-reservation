"use strict";

const form = document.getElementById("operations-form");
const statusLine = document.getElementById("operations-status");
const result = document.getElementById("operations-result");
const beijingDate = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" });
const operationButtons = [...form.querySelectorAll("button")];
let shownCodeDate = null;
let currentIdentity = null;

operationButtons.forEach(button => { button.disabled = true; });

function extractErrorMessage(payload, fallback, status) {
  if (payload && typeof payload === "object") {
    if (typeof payload.detail === "string" && payload.detail) return payload.detail;
    if (payload.detail && typeof payload.detail === "object" && typeof payload.detail.message === "string" && payload.detail.message) {
      return payload.detail.message;
    }
    if (typeof payload.message === "string" && payload.message) return payload.message;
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
  if (response.status === 204) return null;
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(extractErrorMessage(payload, "请求失败，请检查教室或日期。", response.status));
    error.status = response.status;
    throw error;
  }
  return payload;
}

function showResult(lines) {
  result.replaceChildren();
  for (const line of lines) {
    const paragraph = document.createElement("p");
    paragraph.textContent = line;
    result.append(paragraph);
  }
  result.hidden = false;
}

function hasPermission(code) {
  return Boolean(currentIdentity && Array.isArray(currentIdentity.permissions)
    && currentIdentity.permissions.includes(code));
}

async function onFormSubmit(event) {
  event.preventDefault();
  if ([...form.querySelectorAll("button")].some(button => button.disabled)) return;
  const action = event.submitter.value;
  const isOpeningHoursAction = ["opening-hours", "save-hours", "clear-hours"].includes(action);
  if (isOpeningHoursAction && !hasPermission("m1:manage_opening_hours")) {
    statusLine.textContent = "当前账号没有开放时段管理权限（缺少 m1:manage_opening_hours）。";
    return;
  }
  const room = form.elements.room.value;
  const day = form.elements.date.value;
  const weekday = form.elements.weekday.value;
  const openHour = form.elements.openHour.valueAsNumber;
  const closeHour = form.elements.closeHour.valueAsNumber;
  result.hidden = true;
  if (!room) {
    statusLine.textContent = "请选择教室。";
    return;
  }
  if (action === "save-hours" && (!Number.isInteger(openHour) || !Number.isInteger(closeHour) ||
      openHour < 0 || openHour > 23 || closeHour < openHour || closeHour > 24)) {
    statusLine.textContent = "请填写有效的开放和关闭整点。";
    return;
  }
  if (action === "statistics" && !day) {
    statusLine.textContent = "请选择统计日期。";
    return;
  }
  const buttons = [...form.querySelectorAll("button")];
  buttons.forEach(button => { button.disabled = true; });
  statusLine.textContent = "正在查询…";
  try {
    const hoursPath = `/operations/rooms/${room}/opening-hours`;
    if (action === "save-hours" || action === "clear-hours") {
      const update = action === "save-hours";
      await request(`${hoursPath}/${weekday}`, update ? {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ open_hour: openHour, close_hour: closeHour }),
      } : { method: "DELETE" });
      statusLine.textContent = update ? "已保存该星期的开放时段。" : "已恢复该星期的默认规则。";
      return;
    }
    const path = `/operations/rooms/${room}/${action}`;
    const payload = await request(action === "statistics" ? `${path}?${new URLSearchParams({ day })}` : path);
    if (form.elements.room.value !== room || (action === "statistics" && form.elements.date.value !== day)) {
      statusLine.textContent = "查询条件已改动，请重新查询。";
      return;
    }
    shownCodeDate = action === "code" ? payload.date : null;
    if (action === "code") {
      showResult([`${payload.room.name} · 北京时间 ${payload.date}`, `今日签到码：${payload.code}`]);
    } else if (action === "maintenance-history") {
      const format = new Intl.DateTimeFormat("zh-CN", {
        timeZone: "Asia/Shanghai", dateStyle: "short", timeStyle: "short",
      });
      showResult(payload.length ? payload.map(entry => {
        const release = entry.released_at
          ? `恢复 ${format.format(new Date(entry.released_at))}` : "仍在维修";
        const location = entry.seat_id === null ? "整室" : `座位 ${entry.seat_id}`;
        return `${entry.source_module} 工单 ${entry.source_id} · ${location} · 下架 ${format.format(new Date(entry.held_at))} · ${release}`;
      }) : ["当前教室没有维修下架记录。"]);
    } else if (action === "opening-hours") {
      const labels = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
      showResult(payload.length ? payload.map(row => {
        const period = row.open_hour === row.close_hour
          ? "关闭" : `${row.open_hour}:00 – ${row.close_hour}:00`;
        return `${labels[row.weekday]} · ${period}`;
      }) : ["当前教室沿用默认开放规则。"]);
    } else {
      showResult([
        `预约：${payload.reservations}`, `已签到：${payload.checked_in}`,
        `未签到违约：${payload.no_show}`, `已取消：${payload.cancelled}`,
      ]);
    }
    statusLine.textContent = "";
  } catch (error) {
    renderStatus(statusLine, error.message, error.status === 401);
  } finally {
    buttons.forEach(button => { button.disabled = false; });
  }
}

async function loadManagedRooms(identity) {
  const permissions = Array.isArray(identity.permissions) ? identity.permissions : [];
  if (!permissions.includes("m1:operate")) {
    const error = new Error("当前账号没有自习室运营权限，请切换账号。");
    error.status = 403;
    throw error;
  }
  const roomsResponse = await fetch("/d/spaces/rooms?include_inactive=false", {
    credentials: "same-origin", cache: "no-store",
  });
  const payload = await roomsResponse.json().catch(() => ({}));
  if (!roomsResponse.ok) {
    const error = new Error(extractErrorMessage(payload, "教室目录加载失败。", roomsResponse.status));
    error.status = roomsResponse.status;
    throw error;
  }
  return payload.items;
}

function initOperationsPage(identity) {
  currentIdentity = identity;
  const hoursFieldset = typeof form.querySelector === "function" ? form.querySelector("fieldset") : null;
  if (hoursFieldset) hoursFieldset.hidden = !hasPermission("m1:manage_opening_hours");
  form.addEventListener("change", () => { result.hidden = true; });
  form.addEventListener("submit", onFormSubmit);
  setInterval(() => {
    if (!result.hidden && shownCodeDate && shownCodeDate !== beijingDate.format(new Date())) {
      result.hidden = true;
      result.replaceChildren();
      statusLine.textContent = "已跨日，请重新获取今日签到码。";
    }
  }, 1000);
  statusLine.textContent = "正在加载可管理教室…";
  loadManagedRooms(identity).then(rooms => {
    for (const room of rooms) form.elements.room.add(new Option(room.name, room.id));
    statusLine.textContent = rooms.length ? "" : "暂无启用的教室。";
    if (rooms.length) operationButtons.forEach(button => { button.disabled = false; });
  }).catch(error => { renderStatus(statusLine, error.message, error.status === 401); });
}

const siteShell = typeof window !== "undefined" ? window.SiteShell : null;
if (siteShell && typeof siteShell.whenAuthorized === "function") {
  siteShell.whenAuthorized().then(identity => {
    if (identity) initOperationsPage(identity);
  });
} else {
  statusLine.textContent = "正在确认登录状态…";
}
