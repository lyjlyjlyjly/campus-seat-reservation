"use strict";

const form = document.getElementById("repair-form");
const fields = form.querySelector("fieldset");
const room = form.elements.room_id;
const status = document.getElementById("report-status");
const reload = document.getElementById("reload-rooms");
const order = document.getElementById("created-order");
const preferredRoom = new URLSearchParams(window.location.search).get("room_id");

async function loadRooms() {
  fields.disabled = true;
  reload.hidden = true;
  status.textContent = "正在加载房间…";
  try {
    const response = await fetch(form.dataset.rooms, { cache: "no-store" });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.message || "房间加载失败。");
    }
    room.replaceChildren(new Option("请选择房间", ""));
    for (const item of data.items) {
      room.add(new Option(item.name, String(item.id)));
    }
    if ([...room.options].some(option => option.value === preferredRoom)) {
      room.value = preferredRoom;
    }
    fields.disabled = data.items.length === 0;
    status.textContent = fields.disabled ? "当前没有可报修的房间。" : "";
    reload.hidden = !fields.disabled;
  } catch (error) {
    status.textContent = error.message;
    reload.hidden = false;
  }
}

function unknownResult() {
  status.textContent = "提交状态暂未确认。";
}

async function submitRepair(event) {
  event.preventDefault();
  if (fields.disabled) return;
  const description = form.elements.description.value.trim();
  if (!description || Array.from(description).length > 1000 || description.includes("\0")) {
    status.textContent = "故障描述须包含 1–1000 个字符，且不能包含空字符。";
    return;
  }

  const payload = {
    room_id: Number(room.value),
    fault_type: form.elements.fault_type.value,
    description,
  };
  fields.disabled = true;
  status.textContent = "正在提交…";
  try {
    const response = await fetch(form.action, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (response.status === 201 && Number.isSafeInteger(data.id) && data.id > 0 &&
        data.status === "REPORTED") {
      order.href = `/m3/orders/${data.id}`;
      order.hidden = false;
      status.textContent = `报修已提交，工单编号 ${data.id}。`;
    } else if (response.status >= 400 && response.status < 500 && data.error && data.message) {
      status.textContent = data.message;
      fields.disabled = response.status === 401 || response.status === 403;
      reload.hidden = !fields.disabled;
    } else {
      unknownResult();
    }
  } catch (_) {
    unknownResult();
  }
}

function initRepairPage() {
  form.addEventListener("submit", submitRepair);
  reload.addEventListener("click", loadRooms);
  loadRooms();
}

const siteShell = typeof window !== "undefined" ? window.SiteShell : null;
if (siteShell && typeof siteShell.whenAuthorized === "function") {
  siteShell.whenAuthorized().then(identity => {
    if (identity) initRepairPage();
  });
}
