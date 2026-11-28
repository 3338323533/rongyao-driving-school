(function () {
  "use strict";

  var STATUSES = ["待联系", "已确认", "已到访", "未到", "已取消"];
  var loginView = document.getElementById("login-view");
  var appView = document.getElementById("app-view");
  var toastEl = document.getElementById("toast");
  var toastTimer;

  function toast(msg) {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove("show"); }, 2400);
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  var PREVIEW_NOTE = "这是静态预览。管理后台需要在服务器上运行 python3 server.py 后才能登录。介绍页上的费用和实拍可以正常查看。";
  var previewMode = /(^|\.)github\.io$/i.test(location.hostname);

  function apiUrl(path) {
    var base = (location.pathname || "/").replace(/[^/]*$/, "");
    return base + String(path || "").replace(/^\//, "");
  }

  function showPreviewNote() {
    previewMode = true;
    var banner = document.getElementById("preview-banner");
    if (banner) {
      banner.hidden = false;
      banner.textContent = PREVIEW_NOTE;
    }
  }

  function api(path, opts) {
    if (previewMode) {
      return Promise.resolve({ ok: false, status: 0, preview: true, data: { error: PREVIEW_NOTE } });
    }
    opts = opts || {};
    opts.credentials = "same-origin";
    opts.headers = opts.headers || {};
    if (opts.body && typeof opts.body === "object") {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.body);
    }
    return fetch(apiUrl(path), opts).then(function (res) {
      var type = res.headers.get("content-type") || "";
      if (type.indexOf("application/json") === -1) {
        return { ok: false, status: res.status, preview: true, data: { error: PREVIEW_NOTE } };
      }
      return res.json().then(function (data) {
        return { ok: res.ok, status: res.status, data: data };
      }).catch(function () {
        return { ok: false, status: res.status, preview: true, data: { error: PREVIEW_NOTE } };
      });
    }).catch(function () {
      return { ok: false, status: 0, data: { error: "无法连接服务器" } };
    });
  }

  function ymdToday() {
    var shifted = new Date(Date.now() + 8 * 60 * 60000);
    var month = shifted.getUTCMonth() + 1;
    var day = shifted.getUTCDate();
    return shifted.getUTCFullYear() + "-" + (month < 10 ? "0" : "") + month + "-" + (day < 10 ? "0" : "") + day;
  }

  function showLogin(message) {
    loginView.hidden = false;
    appView.hidden = true;
    var box = document.getElementById("login-error");
    if (message) {
      box.hidden = false;
      box.textContent = message;
    } else {
      box.hidden = true;
      box.textContent = "";
    }
  }

  function showApp() {
    loginView.hidden = true;
    appView.hidden = false;
  }

  function renderStats(today, cap) {
    var el = document.getElementById("admin-stat");
    if (!el || !today) return;
    cap = typeof cap === "number" ? cap : today.cap;
    var parts = ['<div class="pill">今日已预约 <strong>' + today.count + "</strong> 人</div>"];
    if (cap > 0) {
      parts.push('<div class="pill">每日上限 ' + cap + " 人</div>");
      parts.push(today.full
        ? '<div class="pill">今日已约满</div>'
        : '<div class="pill">今日还可预约 ' + today.remaining + " 人</div>");
    } else {
      parts.push('<div class="pill">每日上限：不限制</div>');
    }
    el.innerHTML = parts.join("");
    var capInput = document.getElementById("f-cap");
    if (capInput && document.activeElement !== capInput) capInput.value = String(cap);
  }

  function statusOptions(current) {
    return STATUSES.map(function (status) {
      return '<option' + (status === current ? " selected" : "") + ">" + status + "</option>";
    }).join("");
  }

  function bindStatus(select) {
    select.addEventListener("change", function () {
      var id = select.getAttribute("data-id");
      api("/api/admin/appointments/" + id, { method: "PATCH", body: { status: select.value } }).then(function (res) {
        if (res.status === 401) { showLogin("登录已过期，请重新登录"); return; }
        if (!res.ok) {
          toast((res.data && res.data.error) || "更新失败");
          loadList();
          return;
        }
        select.className = "st-" + select.value;
        toast("已更新为「" + select.value + "」");
        if (res.data && res.data.today) renderStats(res.data.today, res.data.today.cap);
      }).catch(function () {
        toast("网络异常，状态可能未保存");
      });
    });
  }

  function renderRows(items) {
    var tbody = document.getElementById("appt-rows");
    var cards = document.getElementById("appt-cards");
    var empty = document.getElementById("appt-empty");
    tbody.innerHTML = "";
    cards.innerHTML = "";
    if (!items || !items.length) {
      empty.hidden = false;
      return;
    }
    empty.hidden = true;
    items.forEach(function (row) {
      var tr = document.createElement("tr");
      tr.innerHTML =
        "<td>" + escapeHtml(row.code) + "</td>" +
        "<td>" + escapeHtml(row.name) + "</td>" +
        '<td><a href="tel:' + escapeHtml(row.phone) + '">' + escapeHtml(row.phone) + "</a></td>" +
        "<td>" + escapeHtml(row.biz) + "</td>" +
        "<td>" + escapeHtml(row.slot_date) + " " + escapeHtml(row.slot_label) + "</td>" +
        "<td>" + escapeHtml(row.note || "—") + "</td>" +
        "<td>" + escapeHtml(row.created_at) + "</td>" +
        '<td><select data-id="' + row.id + '" class="st-' + escapeHtml(row.status) + '">' + statusOptions(row.status) + "</select></td>";
      tbody.appendChild(tr);
      var card = document.createElement("article");
      card.className = "card appt-card";
      card.innerHTML =
        "<p><strong>" + escapeHtml(row.code) + "</strong> · " + escapeHtml(row.name) + "</p>" +
        '<p><a href="tel:' + escapeHtml(row.phone) + '">' + escapeHtml(row.phone) + "</a> · " + escapeHtml(row.biz) + "</p>" +
        "<p>" + escapeHtml(row.slot_date) + " " + escapeHtml(row.slot_label) + "</p>" +
        "<p>" + escapeHtml(row.note || "无备注") + "</p>" +
        '<p><select data-id="' + row.id + '" class="st-' + escapeHtml(row.status) + '">' + statusOptions(row.status) + "</select></p>";
      cards.appendChild(card);
    });
    tbody.querySelectorAll("select[data-id]").forEach(bindStatus);
    cards.querySelectorAll("select[data-id]").forEach(bindStatus);
  }

  function loadList() {
    var date = document.getElementById("f-date").value;
    var status = document.getElementById("f-status").value;
    var keyword = document.getElementById("f-q").value.trim();
    var query = [];
    if (date) query.push("date=" + encodeURIComponent(date));
    if (status) query.push("status=" + encodeURIComponent(status));
    if (keyword) query.push("q=" + encodeURIComponent(keyword));
    return api("/api/admin/appointments" + (query.length ? "?" + query.join("&") : "")).then(function (res) {
      if (res.status === 401) { showLogin("登录已过期，请重新登录"); return; }
      if (!res.ok) { toast((res.data && res.data.error) || "加载失败"); return; }
      renderStats(res.data.today, res.data.dailyCap);
      renderRows(res.data.items || []);
    });
  }

  function loadSettings() {
    return api("/api/admin/settings").then(function (res) {
      if (res.status === 401) { showLogin("登录已过期，请重新登录"); return; }
      if (!res.ok) { toast((res.data && res.data.error) || "读取驾校信息失败"); return; }
      ["school_name", "school_name_en", "address", "address_short", "phone", "wechat", "hours"].forEach(function (key) {
        var input = document.getElementById(key);
        if (input && document.activeElement !== input) input.value = res.data[key] || "";
      });
    });
  }

  function showTab(name) {
    document.querySelectorAll(".admin-tabs [data-tab]").forEach(function (btn) {
      btn.classList.toggle("is-on", btn.getAttribute("data-tab") === name);
    });
    document.getElementById("panel-appt").hidden = name !== "appt";
    document.getElementById("panel-info").hidden = name !== "info";
    if (name === "info") loadSettings();
  }

  document.querySelectorAll(".admin-tabs [data-tab]").forEach(function (btn) {
    btn.addEventListener("click", function () { showTab(btn.getAttribute("data-tab")); });
  });

  document.getElementById("login-form").addEventListener("submit", function (event) {
    event.preventDefault();
    api("/api/admin/login", {
      method: "POST",
      body: { password: document.getElementById("admin-password").value }
    }).then(function (res) {
      if (res.preview) { showPreviewNote(); showLogin(PREVIEW_NOTE); return; }
      if (!res.ok) { showLogin((res.data && res.data.error) || "登录失败"); return; }
      document.getElementById("admin-password").value = "";
      showApp();
      var dateEl = document.getElementById("f-date");
      if (!dateEl.value) dateEl.value = ymdToday();
      loadList();
    }).catch(function () { showLogin("无法连接服务器"); });
  });

  document.getElementById("btn-logout").addEventListener("click", function () {
    api("/api/admin/logout", { method: "POST", body: {} }).finally(function () { showLogin(); });
  });

  document.getElementById("filter-form").addEventListener("submit", function (event) {
    event.preventDefault();
    loadList();
  });
  document.getElementById("btn-today").addEventListener("click", function () {
    document.getElementById("f-date").value = ymdToday();
    document.getElementById("f-status").value = "";
    document.getElementById("f-q").value = "";
    loadList();
  });

  document.getElementById("cap-form").addEventListener("submit", function (event) {
    event.preventDefault();
    var cap = Number(document.getElementById("f-cap").value);
    if (!Number.isFinite(cap) || cap < 0 || cap > 9999) {
      toast("上限须为 0–9999 的整数，0 表示不限制");
      return;
    }
    api("/api/admin/settings", { method: "PUT", body: { dailyCap: cap } }).then(function (res) {
      if (res.status === 401) { showLogin("登录已过期，请重新登录"); return; }
      if (!res.ok) { toast((res.data && res.data.error) || "保存失败"); return; }
      toast(cap === 0 ? "已取消每日人数上限" : "每日上限已设为 " + cap + " 人");
      renderStats(res.data.today, res.data.dailyCap);
    });
  });

  document.getElementById("info-form").addEventListener("submit", function (event) {
    event.preventDefault();
    var form = event.target;
    var error = document.getElementById("info-error");
    error.hidden = true;
    api("/api/admin/settings", {
      method: "PUT",
      body: {
        school_name: form.school_name.value,
        school_name_en: form.school_name_en.value,
        address: form.address.value,
        address_short: form.address_short.value,
        phone: form.phone.value,
        wechat: form.wechat.value,
        hours: form.hours.value
      }
    }).then(function (res) {
      if (res.status === 401) { showLogin("登录已过期，请重新登录"); return; }
      if (!res.ok) {
        error.hidden = false;
        error.textContent = (res.data && res.data.error) || "保存失败";
        return;
      }
      toast("驾校信息已保存");
    }).catch(function () {
      error.hidden = false;
      error.textContent = "网络异常，可能没有保存";
    });
  });

  api("/api/admin/session").then(function (res) {
    if (res.preview) { showPreviewNote(); showLogin(); return; }
    if (res.ok && res.data && res.data.ok) {
      showApp();
      document.getElementById("f-date").value = ymdToday();
      loadList();
    } else if (res.status === 0) {
      showLogin(res.data && res.data.error);
    } else {
      showLogin();
    }
  });
})();
