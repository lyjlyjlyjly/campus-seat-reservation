/* D-R02 role permission editor; all values are rendered with textContent. */
(function () {
  "use strict";

  var select = document.getElementById("role-select");
  var list = document.getElementById("permission-list");
  var save = document.getElementById("save-role-permissions");
  var feedback = document.getElementById("role-permissions-feedback");
  var roles = [];
  var permissions = [];

  function say(message, kind) {
    feedback.textContent = message;
    feedback.dataset.kind = kind || "";
  }

  function request(method, path, body) {
    var options = {
      method: method,
      credentials: "same-origin",
      cache: "no-store",
      headers: { Accept: "application/json" }
    };
    if (body !== undefined) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    return fetch(path, options).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (payload) {
        if (!response.ok) {
          throw new Error(payload.message || "请求失败（" + response.status + "）");
        }
        return payload;
      });
    });
  }

  function selectedRole() {
    return roles.find(function (role) { return role.code === select.value; }) || null;
  }

  function renderPermissions() {
    var role = selectedRole();
    list.replaceChildren();
    if (!role) {
      list.disabled = true;
      save.disabled = true;
      return;
    }

    var locked = role.code === "admin";
    list.disabled = locked;
    permissions.forEach(function (permission) {
      var label = document.createElement("label");
      var checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.value = permission.code;
      checkbox.checked = role.permission_codes.indexOf(permission.code) >= 0;
      checkbox.disabled = locked;
      label.appendChild(checkbox);
      label.appendChild(document.createTextNode(" " + permission.code + " · " + permission.description));
      list.appendChild(label);
    });
    save.disabled = locked;
    if (locked) say("内置 admin 角色权限不可修改。", "warn");
    else say("当前权限变更只影响后续请求。", "info");
  }

  function loadRoles(preferredCode, loadedMessage, keepCurrentMessage) {
    select.disabled = true;
    save.disabled = true;
    if (!keepCurrentMessage) say("正在读取角色权限…", "warn");
    request("GET", "/m2/auth/roles").then(function (payload) {
      if (!Array.isArray(payload.items) || !Array.isArray(payload.permissions)) {
        throw new Error("角色权限响应格式无效");
      }
      roles = payload.items;
      permissions = payload.permissions;
      select.replaceChildren();
      roles.forEach(function (role) {
        var option = document.createElement("option");
        option.value = role.code;
        option.textContent = role.name + "（" + role.code + "）";
        select.appendChild(option);
      });
      select.disabled = false;
      var firstEditable = roles.find(function (role) { return role.code !== "admin"; });
      select.value = preferredCode || (firstEditable && firstEditable.code) || (roles[0] && roles[0].code) || "";
      renderPermissions();
      say(loadedMessage || "角色权限已加载。", "ok");
    }).catch(function (error) {
      say("无法加载角色权限：" + error.message, "bad");
    });
  }

  function initRolePermissionsPage() {
    select.addEventListener("change", renderPermissions);
    save.addEventListener("click", function () {
      var role = selectedRole();
      if (!role || role.code === "admin") return;
      var permissionCodes = Array.prototype.filter.call(
        list.querySelectorAll('input[type="checkbox"]'),
        function (checkbox) { return checkbox.checked; }
      ).map(function (checkbox) { return checkbox.value; });
      save.disabled = true;
      request("PUT", "/m2/auth/roles/" + encodeURIComponent(role.code) + "/permissions", {
        permission_codes: permissionCodes
      }).then(function (updated) {
        var savedMessage = "权限已保存，后续请求立即按新映射校验。";
        say(savedMessage, "ok");
        loadRoles(updated.code, savedMessage, true);
      }).catch(function (error) {
        say("保存失败：" + error.message, "bad");
        save.disabled = false;
      });
    });
    loadRoles();
  }

  var siteShell = window.SiteShell;
  if (siteShell && typeof siteShell.whenAuthorized === "function") {
    siteShell.whenAuthorized().then(function (identity) {
      if (identity) initRolePermissionsPage();
    });
  }
})();
