(() => {
  const api = "/d/spaces";
  const configs = {
    buildings: {
      title: "楼宇",
      columns: [["code", "编码"], ["name", "名称"], ["is_active", "状态"]],
      create: [["code", "编码", "text"], ["name", "名称", "text"]],
      edit: [["name", "名称", "text"], ["is_active", "启用", "checkbox"]],
    },
    departments: {
      title: "院系",
      columns: [["code", "编码"], ["name", "名称"], ["is_active", "状态"]],
      create: [["code", "编码", "text"], ["name", "名称", "text"]],
      edit: [["name", "名称", "text"], ["is_active", "启用", "checkbox"]],
    },
    rooms: {
      title: "房间",
      columns: [["name", "名称"], ["building_name", "楼宇"], ["room_type", "类型"], ["department_name", "院系"], ["capacity", "容量"], ["is_active", "状态"]],
      create: [["name", "名称", "text"], ["capacity", "容量", "number"], ["building_id", "楼宇", "building"], ["room_type", "类型编码", "text"], ["department_code", "院系（可空）", "department"]],
      edit: [["name", "名称", "text"], ["capacity", "容量", "number"], ["building_id", "楼宇", "building"], ["room_type", "类型编码", "text"], ["department_code", "院系（可空）", "department"], ["is_active", "启用", "checkbox"]],
    },
    seats: {
      title: "座位",
      columns: [["room_name", "房间"], ["label", "编号"], ["location", "位置"], ["has_power", "插座"], ["is_active", "状态"]],
      create: [["room_id", "房间", "room"], ["label", "编号", "text"], ["location", "位置", "text"], ["has_power", "有插座", "checkbox"]],
      edit: [["label", "编号", "text"], ["location", "位置", "text"], ["has_power", "有插座", "checkbox"], ["is_active", "启用", "checkbox"]],
    },
  };

  const feedback = document.querySelector("#feedback");
  const form = document.querySelector("#record-form");
  const formFields = document.querySelector("#form-fields");
  const formTitle = document.querySelector("#form-title");
  const tableHead = document.querySelector("#table-head");
  const tableBody = document.querySelector("#table-body");
  let resource = "buildings";
  let editing = null;

  async function request(path, options = {}) {
    const response = await fetch(`${api}${path}`, {
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    if (response.status === 204) return null;
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const message = data.message || data.detail?.message || data.detail || `请求失败（${response.status}）`;
      throw new Error(typeof message === "string" ? message : "请求参数不合法");
    }
    return data;
  }

  function showMessage(message, isError = false) {
    feedback.textContent = message;
    feedback.classList.toggle("is-error", isError);
  }

  function addCell(row, value) {
    const cell = document.createElement("td");
    cell.textContent = value == null ? "—" : String(value);
    row.append(cell);
  }

  async function parentOptions(kind) {
    const endpoint = kind === "building" ? "buildings" : kind === "department" ? "departments" : "rooms";
    const result = await request(`/${endpoint}?include_inactive=false`);
    return result.items;
  }

  async function makeControl(field, record = null) {
    const [name, label, kind] = field;
    const wrapper = document.createElement("label");
    wrapper.className = `field${kind === "checkbox" ? " checkbox-field" : ""}`;
    const caption = document.createElement("span");
    caption.textContent = label;
    wrapper.append(caption);
    let control;
    if (kind === "checkbox") {
      control = document.createElement("input");
      control.type = "checkbox";
      control.name = name;
    } else if (["building", "department", "room"].includes(kind)) {
      control = document.createElement("select");
      control.name = name;
      const items = await parentOptions(kind);
      const nullable = kind === "department" || (kind === "building" && record);
      if (nullable) {
        const empty = document.createElement("option");
        empty.value = "";
        empty.textContent = kind === "department" ? "不限定院系" : "未分配楼宇";
        control.append(empty);
      }
      for (const item of items) {
        const option = document.createElement("option");
        option.value = String(kind === "building" ? item.id : kind === "department" ? item.code : item.id);
        option.textContent = kind === "building" ? item.name : kind === "department" ? item.name : `${item.name}（${item.building_name || "未分配楼宇"}）`;
        control.append(option);
      }
      const currentValue = record && (kind === "building"
        ? record.building_id
        : kind === "department" ? record.department_code : record.room_id);
      if (currentValue != null && !items.some(item => String(
        kind === "building" ? item.id : kind === "department" ? item.code : item.id
      ) === String(currentValue))) {
        const option = document.createElement("option");
        option.value = String(currentValue);
        const parentName = kind === "building"
          ? record.building_name
          : kind === "department" ? record.department_name : record.room_name;
        option.textContent = `${parentName || currentValue}（已停用）`;
        control.append(option);
      }
      if (!items.length && !nullable && currentValue == null) control.disabled = true;
    } else {
      control = document.createElement("input");
      control.type = kind;
      control.name = name;
      control.required = true;
      if (kind === "number") control.min = "1";
      if (name === "room_type") control.value = "STUDY_ROOM";
    }
    if (control.tagName === "SELECT") {
      control.required = name !== "department_code" && !(name === "building_id" && record);
    }
    wrapper.append(control);
    return wrapper;
  }

  async function openForm(record = null) {
    editing = record;
    formTitle.textContent = record ? `编辑${configs[resource].title}` : `新增${configs[resource].title}`;
    formFields.replaceChildren();
    const fields = record ? configs[resource].edit : configs[resource].create;
    for (const field of fields) formFields.append(await makeControl(field, record));
    for (const control of formFields.querySelectorAll("input, select")) {
      if (!record) continue;
      const key = control.name;
      if (control.type === "checkbox") control.checked = Boolean(record[key]);
      else control.value = record[key] == null ? "" : String(record[key]);
    }
    form.hidden = false;
    form.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function renderValue(key, value) {
    if (key === "is_active") {
      const state = document.createElement("span");
      state.className = `state-pill${value ? "" : " is-inactive"}`;
      state.textContent = value ? "启用" : "停用";
      return state;
    }
    if (key === "has_power") return value ? "有" : "无";
    return value == null ? "—" : String(value);
  }

  async function load() {
    const config = configs[resource];
    document.querySelector("#resource-title").textContent = config.title;
    tableHead.replaceChildren();
    const header = document.createElement("tr");
    for (const [, label] of config.columns) addCell(header, label);
    addCell(header, "操作");
    tableHead.append(header);
    tableBody.replaceChildren();
    try {
      const result = await request(`/${resource}?include_inactive=true`);
      for (const record of result.items) {
        const row = document.createElement("tr");
        for (const [key] of config.columns) {
          const cell = document.createElement("td");
          const value = renderValue(key, record[key]);
          if (value instanceof Node) cell.append(value);
          else cell.textContent = value;
          row.append(cell);
        }
        const actions = document.createElement("td");
        const edit = document.createElement("button");
        edit.className = "row-action";
        edit.type = "button";
        edit.textContent = "编辑";
        edit.addEventListener("click", () => openForm(record).catch(error => showMessage(error.message, true)));
        const deactivate = document.createElement("button");
        deactivate.className = "row-action";
        deactivate.type = "button";
        deactivate.textContent = record.is_active ? "停用" : "已停用";
        deactivate.disabled = !record.is_active;
        deactivate.addEventListener("click", async () => {
          const id = record.id ?? record.code;
          if (!window.confirm(`确定停用此${config.title}吗？`)) return;
          try {
            await request(`/${resource}/${encodeURIComponent(id)}`, { method: "DELETE" });
            showMessage(`${config.title}已停用`);
            await load();
          } catch (error) { showMessage(error.message, true); }
        });
        actions.append(edit, deactivate);
        row.append(actions);
        tableBody.append(row);
      }
      if (!result.items.length) {
        const row = document.createElement("tr");
        row.className = "empty-row";
        const cell = document.createElement("td");
        cell.colSpan = config.columns.length + 1;
        cell.textContent = "暂无记录";
        row.append(cell);
        tableBody.append(row);
      }
    } catch (error) {
      showMessage(error.message, true);
    }
  }

  function initSpacesPage() {
    document.querySelectorAll(".resource-button").forEach(button => {
      button.addEventListener("click", () => {
        document.querySelectorAll(".resource-button").forEach(item => item.classList.remove("is-active"));
        button.classList.add("is-active");
        resource = button.dataset.resource;
        form.hidden = true;
        showMessage("");
        load();
      });
    });

    document.querySelector("#new-record").addEventListener("click", () => {
      openForm().catch(error => showMessage(error.message, true));
    });
    document.querySelector("#cancel-edit").addEventListener("click", () => { form.hidden = true; });
    form.addEventListener("submit", async event => {
      event.preventDefault();
      const values = {};
      for (const control of formFields.querySelectorAll("input, select")) {
        if (control.disabled) continue;
        if (control.type === "checkbox") values[control.name] = control.checked;
        else if (["department_code", "building_id"].includes(control.name) && control.value === "") values[control.name] = null;
        else if (["building_id", "room_id"].includes(control.name)) values[control.name] = Number(control.value);
        else values[control.name] = control.type === "number" ? Number(control.value) : control.value;
      }
      const id = editing ? (editing.id ?? editing.code) : null;
      const path = editing ? `/${resource}/${encodeURIComponent(id)}` : `/${resource}`;
      try {
        await request(path, { method: editing ? "PUT" : "POST", body: JSON.stringify(values) });
        showMessage(`${configs[resource].title}已保存`);
        form.hidden = true;
        await load();
      } catch (error) { showMessage(error.message, true); }
    });

    load();
  }

  const siteShell = window.SiteShell;
  if (siteShell && typeof siteShell.whenAuthorized === "function") {
    siteShell.whenAuthorized().then(identity => { if (identity) initSpacesPage(); });
  }
})();
