(function () {
  "use strict";

  var PREVIEW_NOTE = "这是静态预览。预约查询需要在服务器上运行 python3 server.py 后才能使用。";
  var previewMode = /(^|\.)github\.io$/i.test(location.hostname);
  var form = document.getElementById("query-form");
  var errorEl = document.getElementById("query-error");
  var result = document.getElementById("query-result");
  var params = new URLSearchParams(location.search);
  if (params.get("code")) document.getElementById("q-code").value = params.get("code");

  function siteBase() {
    return (location.pathname || "/").replace(/[^/]*$/, "");
  }
  function apiUrl(path) {
    return siteBase() + String(path || "").replace(/^\//, "");
  }
  function showPreview() {
    previewMode = true;
    var banner = document.getElementById("preview-banner");
    if (banner) {
      banner.hidden = false;
      banner.textContent = PREVIEW_NOTE;
    }
  }
  if (previewMode) showPreview();

  if (!previewMode) fetch(apiUrl("/api/public/site")).then(function (res) {
    var type = res.headers.get("content-type") || "";
    if (type.indexOf("application/json") === -1) throw new Error("preview");
    return res.json();
  }).then(function (site) {
    document.querySelectorAll("[data-site]").forEach(function (el) {
      var key = el.getAttribute("data-site");
      if (site[key]) el.textContent = site[key];
    });
    var contact = document.getElementById("r-contact");
    if (contact) {
      var phone = site.phone && site.phone !== "待补充" ? "电话 " + site.phone : "电话待补充";
      contact.textContent = (site.school_name || "荣耀驾校") + " · " + (site.address || "") + " · " + phone;
    }
  }).catch(function (err) {
    if (err && err.message === "preview") showPreview();
  });

  function showError(message) {
    errorEl.hidden = !message;
    errorEl.textContent = message || "";
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    if (previewMode) {
      showPreview();
      showError(PREVIEW_NOTE);
      return;
    }
    showError("");
    result.hidden = true;
    var code = (form.code.value || "").replace(/\s+/g, "").toUpperCase();
    var phone = (form.phone.value || "").replace(/\D/g, "");
    var submit = document.getElementById("query-submit");
    submit.disabled = true;
    submit.textContent = "正在查询";
    fetch(apiUrl("/api/public/query"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: code, phone: phone })
    }).then(function (res) {
      var type = res.headers.get("content-type") || "";
      if (type.indexOf("application/json") === -1) throw new Error("preview");
      return res.json().then(function (data) { return { ok: res.ok, data: data }; });
    }).then(function (res) {
      submit.disabled = false;
      submit.textContent = "查询";
      if (!res.ok) {
        showError((res.data && res.data.error) || "没有查到这条预约");
        return;
      }
      var item = res.data.item;
      document.getElementById("r-code").textContent = item.code;
      document.getElementById("r-name").textContent = item.name;
      document.getElementById("r-biz").textContent = item.biz;
      document.getElementById("r-slot").textContent = item.slot_date + " " + item.slot_label;
      document.getElementById("r-status").textContent = item.status;
      document.getElementById("r-note").textContent = item.note || "无";
      document.getElementById("r-time").textContent = item.created_at;
      result.hidden = false;
    }).catch(function (err) {
      submit.disabled = false;
      submit.textContent = "查询";
      if (err && err.message === "preview") showPreview();
      showError(err && err.message === "preview" ? PREVIEW_NOTE : "网络异常，请稍后再查");
    });
  });
})();
