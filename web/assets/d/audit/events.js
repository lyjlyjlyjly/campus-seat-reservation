(function () {
  "use strict";

  var body = document.querySelector("#audit-table tbody");
  var feedback = document.getElementById("audit-feedback");
  var refresh = document.getElementById("audit-refresh");
  var older = document.getElementById("audit-older");
  var beforeId = null;
  var busy = false;

  function setFeedback(message, kind) {
    feedback.textContent = message;
    feedback.dataset.kind = kind || "";
  }

  function addRow(event) {
    var row = document.createElement("tr");
    ["id", "occurred_at", "actor_user_id", "action_code", "object_type", "object_id"]
      .forEach(function (field) {
        var cell = document.createElement("td");
        cell.textContent = String(event[field]);
        row.appendChild(cell);
      });
    body.appendChild(row);
  }

  function load(reset) {
    if (busy) return;
    busy = true;
    refresh.disabled = true;
    older.disabled = true;
    if (reset) {
      beforeId = null;
      body.replaceChildren();
    }
    var query = new URLSearchParams({ limit: "50" });
    if (beforeId !== null) query.set("before_id", String(beforeId));

    fetch("/m2/audit/events?" + query.toString(), {
      credentials: "same-origin",
      cache: "no-store"
    })
      .then(function (response) {
        if (!response.ok) throw new Error(response.status === 401 || response.status === 403
          ? "请使用管理员账号登录。"
          : "读取审计记录失败，请稍后重试。");
        return response.json();
      })
      .then(function (result) {
        result.items.forEach(addRow);
        if (result.items.length > 0) {
          beforeId = result.items[result.items.length - 1].id;
        }
        older.disabled = result.items.length < 50;
        setFeedback(result.items.length ? "已加载 " + result.items.length + " 条事件。" : "暂无更多事件。", "ok");
      })
      .catch(function (error) {
        setFeedback(error.message || "读取审计记录失败。", "bad");
      })
      .finally(function () {
        busy = false;
        refresh.disabled = false;
      });
  }

  function initAuditPage() {
    refresh.addEventListener("click", function () { load(true); });
    older.addEventListener("click", function () { load(false); });
    load(true);
  }

  var siteShell = typeof window !== "undefined" ? window.SiteShell : null;
  if (siteShell && typeof siteShell.whenAuthorized === "function") {
    siteShell.whenAuthorized().then(function (identity) {
      if (identity) initAuditPage();
    });
  }
})();
