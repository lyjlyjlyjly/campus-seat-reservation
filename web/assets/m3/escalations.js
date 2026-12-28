"use strict";
(() => {
  const {beijingTime} = typeof module !== "undefined" && module.exports ? require("./time.js") : window.M3Time;
  const stages = {ASSIGNMENT_TIMEOUT: "派单超时", REPAIR_TIMEOUT: "维修超时"};
  const states = {REPORTED: "已报修", IN_REPAIR: "维修中", ASSIGNED: "已派单", PENDING_ACCEPTANCE: "待验收", DONE: "已完成", REVOKED: "已撤销"};
  const label = (map, value) => Object.prototype.hasOwnProperty.call(map, value) ? map[value] : "未知";
  const validId = value => Number.isSafeInteger(value) && value > 0;

  function whenAuthorized(siteShell, action) {
    const shell = siteShell || (typeof window !== "undefined" ? window.SiteShell : null);
    if (!shell || typeof shell.whenAuthorized !== "function") return Promise.resolve(false);
    return Promise.resolve(shell.whenAuthorized()).then(identity => identity ? action() : false);
  }

  function mountEscalations(doc, fetcher, siteShell) {
    const get = id => doc.getElementById(id);
    const page = get("escalations-page"), message = get("escalations-message");
    const login = get("escalations-login"), stage = get("escalations-stage");
    const reload = get("reload-escalations"), more = get("more-escalations");
    const content = get("escalations-content");
    let items = [], nextBeforeId = null, loading = false;
    const say = (text, kind = "info") => { message.textContent = text; message.dataset.kind = kind; };
    const element = (tag, text) => { const node = doc.createElement(tag); if (text !== undefined) node.textContent = text; return node; };
    function sync() {
      reload.disabled = loading;
      stage.disabled = loading;
      more.disabled = loading;
      more.hidden = !nextBeforeId;
      page.setAttribute("aria-busy", String(loading));
    }
    function clearPrivate() { items = []; nextBeforeId = null; content.replaceChildren(); }
    function render() {
      content.replaceChildren();
      if (!items.length) { content.append(element("p", "当前筛选下暂无超时升级记录。")); return; }
      const list = element("ul"); list.className = "order-list";
      for (const item of items) {
        const row = element("li");
        row.append(element("h2", `#${item.repair_order_id} · ${label(stages, item.stage)}`));
        row.append(element("p", `当前状态：${label(states, item.status)} · 阈值：${item.threshold_hours} 小时`));
        row.append(element("p", `阶段开始：${beijingTime(item.stage_started_at)}`));
        row.append(element("p", `截止：${beijingTime(item.deadline_at)}`));
        row.append(element("p", `升级记录：${beijingTime(item.escalated_at)}`));
        if (validId(item.repair_order_id)) {
          const link = element("a", "查看工单详情");
          link.href = `/m3/orders/${item.repair_order_id}?from=escalations`;
          row.append(link);
        }
        list.append(row);
      }
      content.append(list);
    }
    function fail(response, data) {
      if ([401, 403, 503].includes(response.status)) clearPrivate();
      say(typeof data?.message === "string" ? data.message : "升级记录暂不可用，请稍后重试。", "error");
      login.hidden = !(response.status === 401 && page.dataset.loginAvailable === "true");
    }
    async function load({append = false} = {}) {
      if (loading || (append && !nextBeforeId)) return;
      loading = true; sync();
      if (!append) { clearPrivate(); say("正在加载超时升级记录…"); }
      const params = new URLSearchParams({limit: "100"});
      if (stage.value) params.set("stage", stage.value);
      if (append) params.set("before_id", String(nextBeforeId));
      try {
        const response = await fetcher(`/m3/work-orders/escalations?${params}`, {credentials: "same-origin", cache: "no-store"});
        let data;
        try { data = await response.json(); } catch { data = {}; }
        if (!response.ok) { fail(response, data); return; }
        if (!Array.isArray(data.items) || !(data.next_before_id === null || validId(data.next_before_id))) {
          fail({status: 500}, {}); return;
        }
        items = append ? items.concat(data.items) : data.items;
        nextBeforeId = data.next_before_id;
        login.hidden = true;
        say(items.length ? `已加载 ${items.length} 条超时升级记录。` : "当前筛选下暂无超时升级记录。");
        render();
      } catch {
        say("网络暂不可用。", "error");
      } finally { loading = false; sync(); }
    }
    const ready = whenAuthorized(siteShell, () => {
      reload.addEventListener("click", () => load());
      more.addEventListener("click", () => load({append: true}));
      stage.addEventListener("change", () => load());
      return load();
    });
    return {ready, load, get items() { return items; }};
  }

  if (typeof module !== "undefined" && module.exports) module.exports = {mountEscalations};
  else document.addEventListener("DOMContentLoaded", () => mountEscalations(document, window.fetch.bind(window), window.SiteShell));
})();
