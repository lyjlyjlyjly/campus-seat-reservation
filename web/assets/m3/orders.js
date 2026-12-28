"use strict";
(() => {
  const categories = { ELECTRICAL: "电气故障", WATER: "给排水故障", FURNITURE: "家具故障", OTHER: "其他故障" };
  const statuses = { REPORTED: "已报修", ASSIGNED: "已派单", IN_REPAIR: "维修中", PENDING_ACCEPTANCE: "待验收", DONE: "已完成" };
  const label = (mapping, value, fallback) => Object.prototype.hasOwnProperty.call(mapping, value) ? mapping[value] : fallback;
  const { beijingTime } = typeof module !== "undefined" && module.exports ? require("./time.js") : window.M3Time;
  const validSummary = item => item && Number.isSafeInteger(item.id) && item.id > 0 && typeof item.room_name === "string";
  const seatText = item => item.seat_label
    ? `座位 ${item.seat_label}${item.seat_location ? `（${item.seat_location}）` : ""}` : "";

  function whenAuthorized(siteShell, action) {
    const shell = siteShell || (typeof window !== "undefined" ? window.SiteShell : null);
    if (!shell || typeof shell.whenAuthorized !== "function") return Promise.resolve(false);
    return Promise.resolve(shell.whenAuthorized()).then(identity => identity ? action() : false);
  }

  function mountOrders(doc, fetcher, siteShell) {
    const page = doc.getElementById("orders-page"), content = doc.getElementById("orders-content");
    const message = doc.getElementById("orders-message"), reload = doc.getElementById("reload-orders"), login = doc.getElementById("orders-login");
    let loading = false, acting = false, uncertain = false;
    const element = (tag, text) => { const node = doc.createElement(tag); if (text !== undefined) node.textContent = text; return node; };
    const say = (text, kind = "info") => { message.textContent = text; message.dataset.kind = kind; };
    function renderList(data) {
      if (!Array.isArray(data.items) || data.total !== data.items.length || !data.items.every(validSummary)) throw new Error("Invalid list response");
      if (data.total === 0) { say("暂无本人的报修工单。", "empty"); return; }
      const list = element("ul");
      list.className = "order-list";
      for (const item of data.items) {
        const row = element("li");
        row.append(element("h2", item.room_name));
        if (seatText(item)) row.append(element("p", seatText(item)));
        row.append(element("p", `${label(categories, item.fault_type, "未知分类")} · ${label(statuses, item.status, "未知状态")}`));
        row.append(element("p", `创建时间：${beijingTime(item.created_at)}`));
        const link = element("a", `查看工单 #${item.id}`);
        link.href = `/m3/orders/${item.id}`;
        row.append(link);
        list.append(row);
      }
      content.append(list);
    }
    function renderDetail(item) {
      if (!validSummary(item) || typeof item.description !== "string"
        || typeof item.can_accept !== "boolean" || typeof item.can_reject !== "boolean") throw new Error("Invalid detail response");
      const details = element("dl");
      function field(name, value, className = "") {
        const entry = element("dd", value);
        entry.className = className;
        details.append(element("dt", name), entry);
      }
      field("工单编号", `#${item.id}`);
      field("房间", item.room_name);
      if (seatText(item)) field("座位", seatText(item));
      field("故障分类", label(categories, item.fault_type, "未知分类"));
      field("当前状态", label(statuses, item.status, "未知状态"));
      field("故障描述", item.description, "order-description");
      field("报修人编号", `#${item.reporter_id}`);
      field("受理人编号", item.assigned_to == null ? "尚未派单" : `#${item.assigned_to}`);
      field("派单人编号", item.assigned_by == null ? "尚未派单" : `#${item.assigned_by}`);
      field("创建时间", beijingTime(item.created_at));
      field("更新时间", beijingTime(item.updated_at));
      field("派单时间", item.assigned_at == null ? "尚未派单" : beijingTime(item.assigned_at));
      field("开始维修", item.started_at == null ? "尚未开始维修" : beijingTime(item.started_at));
      field("提交完工", item.completed_at == null ? "尚未提交完工" : beijingTime(item.completed_at));
      field("验收时间", item.accepted_at == null ? "尚未验收" : beijingTime(item.accepted_at));
      field("评价", item.rating == null ? "暂无评价" : `${item.rating} 星`);
      content.append(details);
      if (item.can_accept || item.can_reject) {
        const actions = element("section");
        actions.className = "order-actions";
        actions.append(element("h2", "验收处理"));
        let rating = null;
        if (item.can_accept) {
          rating = element("select");
          rating.id = "accept-rating";
          const none = element("option", "暂不评价");
          none.value = "";
          rating.append(none);
          for (let stars = 1; stars <= 5; stars++) {
            const option = element("option", `${stars} 星`);
            option.value = String(stars);
            rating.append(option);
          }
          rating.value = "5";
          actions.append(rating);
          const acceptButton = element("button", "验收通过");
          acceptButton.type = "button";
          acceptButton.addEventListener("click", () => act("accept", rating));
          actions.append(acceptButton);
        }
        if (item.can_reject) {
          const rejectButton = element("button", "驳回返修");
          rejectButton.type = "button";
          rejectButton.className = "danger";
          rejectButton.addEventListener("click", () => act("reject"));
          actions.append(rejectButton);
        }
        content.append(actions);
      }
    }
    function unknown() {
      uncertain = true;
      say("验收状态暂未确认。", "error");
    }
    async function load(keepMessage = false) {
      if (loading) return false;
      loading = true;
      reload.disabled = true;
      page.setAttribute("aria-busy", "true");
      login.hidden = true;
      content.replaceChildren(); // 重新授权失败时不保留上一次的工单正文。
      if (!keepMessage) say("正在加载工单…");
      try {
        const url = page.dataset.mode === "detail" ? `/m3/work-orders/${encodeURIComponent(page.dataset.orderId)}` : "/m3/work-orders";
        const response = await fetcher(url, { credentials: "same-origin", cache: "no-store" });
        const data = await response.json();
        if (!response.ok) {
          say(typeof data.message === "string" ? data.message : "工单读取失败，请稍后重试。", "error");
          login.hidden = !(response.status === 401 && page.dataset.loginAvailable === "true");
          return false;
        }
        uncertain = false;
        if (page.dataset.mode === "detail") {
          renderDetail(data);
          if (!keepMessage) say("工单详情已加载。", "success");
        } else {
          renderList(data);
          if (!keepMessage) say(data.total === 0 ? "暂无本人的报修工单。" : `已加载 ${data.total} 条本人工单。`, data.total === 0 ? "empty" : "success");
        }
        return true;
      } catch (_) {
        content.replaceChildren();
        say("工单加载失败，请重试。", "error");
        return false;
      } finally {
        loading = false;
        reload.disabled = false;
        page.setAttribute("aria-busy", "false");
      }
    }
    async function act(action, ratingSelect) {
      if (loading || acting || uncertain) return;
      const rating = action === "accept" && ratingSelect && ratingSelect.value !== "" ? Number(ratingSelect.value) : null;
      const body = rating === null ? {} : { rating };
      acting = true;
      reload.disabled = true;
      page.setAttribute("aria-busy", "true");
      say(action === "accept" ? "正在提交验收…" : "正在提交驳回…");
      try {
        const response = await fetcher(`/m3/work-orders/${encodeURIComponent(page.dataset.orderId)}/${action}`, {
          method: "POST", credentials: "same-origin", cache: "no-store",
          headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
        });
        const data = await response.json();
        const id = Number(page.dataset.orderId);
        const accepted = action === "accept" && response.status === 200 && data?.id === id
          && data.status === "DONE" && typeof data.accepted_at === "string"
          && data.accepted_at === data.updated_at && data.rating === rating;
        const rejected = action === "reject" && response.status === 200 && data?.id === id
          && data.status === "IN_REPAIR" && data.completed_at === null
          && data.accepted_at === null && data.rating === null && typeof data.updated_at === "string";
        if (accepted || rejected) {
          const refreshed = await load(true);
          say(refreshed
            ? (action === "accept" ? "验收已通过，工单已完成。" : "已驳回返修，工单回到维修中。")
            : "操作状态暂未确认。", refreshed ? "success" : "error");
        } else if (!response.ok && response.status < 500 && typeof data?.error === "string" && typeof data.message === "string") {
          say(data.message, "error");
          login.hidden = !(response.status === 401 && page.dataset.loginAvailable === "true");
          if (response.status === 409 || response.status === 404) await load(true);
        } else if (response.status === 503 && ["database_busy", "auth_unavailable", "schema_unavailable", "storage_unavailable", "dependency_unavailable"].includes(data?.error)) {
          say(typeof data.message === "string" ? data.message : "服务暂不可用，请稍后重试。", "error");
        } else {
          unknown();
        }
      } catch (_) {
        unknown();
      } finally {
        acting = false;
        reload.disabled = false;
        page.setAttribute("aria-busy", "false");
      }
    }
    return {
      ready: whenAuthorized(siteShell, () => {
        reload.addEventListener("click", () => load());
        return load();
      })
    };
  }
  if (typeof module !== "undefined" && module.exports) module.exports = { beijingTime, mountOrders };
  else mountOrders(document, window.fetch.bind(window), window.SiteShell);
})();
