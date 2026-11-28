(function () {
  "use strict";

  var toastEl = document.getElementById("toast");
  var toastTimer;
  var siteInfo = null;
  var schedule = null;
  var lastFocus = null;

  function toast(msg) {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove("show"); }, 2400);
  }

  var PREVIEW_NOTE = "这是静态预览。预约、进度查询和管理后台需要在服务器上运行 python3 server.py 后才能使用。介绍、费用和实拍可以正常查看。";
  var previewMode = /(^|\.)github\.io$/i.test(location.hostname);

  function apiUrl(path) {
    var base = (location.pathname || "/").replace(/[^/]*$/, "");
    return base + String(path || "").replace(/^\//, "");
  }

  function showPreview() {
    previewMode = true;
    var banner = document.getElementById("preview-banner");
    if (banner) {
      banner.hidden = false;
      banner.textContent = PREVIEW_NOTE;
    }
    var meter = document.getElementById("home-meter");
    if (meter) meter.innerHTML = '<span class="count">静态预览不统计今日名额</span>';
    var dialogMeter = document.getElementById("dialog-meter");
    if (dialogMeter) dialogMeter.innerHTML = '<span class="count">静态预览暂不开放预约</span>';
    var sel = document.getElementById("f-slot");
    if (sel) {
      sel.innerHTML = "";
      var opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "静态预览暂不开放预约";
      sel.appendChild(opt);
    }
  }

  function fetchJson(url, opts) {
    if (previewMode) return Promise.reject(new Error("preview"));
    return fetch(apiUrl(url), opts).then(function (res) {
      var type = res.headers.get("content-type") || "";
      if (type.indexOf("application/json") === -1) {
        throw new Error("preview");
      }
      return res.json().then(function (data) {
        return { ok: res.ok, status: res.status, data: data };
      });
    });
  }

  document.querySelectorAll("img").forEach(function (img) {
    function mark() {
      if (!img.getAttribute("src")) return;
      if (img.complete && img.naturalWidth === 0) img.classList.add("is-broken");
    }
    img.addEventListener("error", function () { img.classList.add("is-broken"); });
    mark();
  });

  function hideSkeleton() {
    document.documentElement.classList.remove("boot");
    try { sessionStorage.setItem("honour-seen", "1"); } catch (e) {}
    var sk = document.getElementById("skeleton");
    if (sk) sk.setAttribute("aria-hidden", "true");
  }
  if (document.documentElement.classList.contains("boot") && !/[?&]skeleton=1(?:&|$)/.test(location.search)) {
    setTimeout(hideSkeleton, 700);
  } else if (!/[?&]skeleton=1(?:&|$)/.test(location.search)) {
    hideSkeleton();
  }

  function applySite(site) {
    siteInfo = site;
    document.querySelectorAll("[data-site]").forEach(function (el) {
      var key = el.getAttribute("data-site");
      if (!key || site[key] == null) return;
      el.textContent = site[key];
    });
    var phone = document.getElementById("phone-link");
    if (phone) {
      if (site.phone_ready) phone.setAttribute("href", "tel:" + site.phone_digits);
      else phone.removeAttribute("href");
    }
    var wechat = document.getElementById("wechat-link");
    if (wechat) {
      if (site.wechat_href) {
        wechat.setAttribute("href", site.wechat_href);
        wechat.setAttribute("rel", "noopener");
      } else {
        wechat.removeAttribute("href");
      }
    }
    var note = document.getElementById("wechat-note");
    if (note) note.hidden = !!(site.phone_ready && site.wechat_ready);
    var copy = document.getElementById("copy-addr");
    if (copy && site.address) copy.setAttribute("data-copy-addr", site.address);
    document.querySelectorAll("[data-hours-status], [data-hours-detail]").forEach(function (el) {
      el.textContent = site.hours_text || "营业时间待补充";
      if (el.hasAttribute("data-hours-status")) {
        el.classList.toggle("is-open", site.open === true);
        el.classList.toggle("is-closed", site.open === false);
      }
    });
    if (site.school_name) document.title = site.school_name + " · 报名与费用说明";
  }

  function meterHtml(day, extra) {
    if (!day) return "今日名额暂时无法读取";
    var html = '<span class="count">' + (day.label || "今日") + "已预约 " + day.count + " 人</span>";
    if (day.cap > 0) {
      html += day.full
        ? '<span class="full">已约满</span>'
        : '<span class="remain">还可预约 ' + day.remaining + " 人</span>";
    } else {
      html += '<span class="remain">不限名额</span>';
    }
    if (extra) html += extra;
    return html;
  }

  function renderHomeMeter() {
    var el = document.getElementById("home-meter");
    if (!el || !schedule || !schedule.days) return;
    var today = schedule.days[0];
    var tomorrow = schedule.days[1];
    var extra = "";
    if (today && today.full && tomorrow && !tomorrow.full && tomorrow.cap > 0) {
      extra = '<span class="remain">明日还可预约 ' + tomorrow.remaining + " 人</span>";
    }
    el.innerHTML = meterHtml(today, extra);
  }

  function fillSlots() {
    var sel = document.getElementById("f-slot");
    if (!sel) return;
    var prev = sel.value;
    sel.innerHTML = "";
    var added = 0;
    (schedule && schedule.days || []).forEach(function (day) {
      (day.slots || []).forEach(function (slot) {
        var opt = document.createElement("option");
        opt.value = day.date + "|" + slot.label;
        opt.textContent = day.label + " " + slot.label + (day.full ? "（已约满）" : "");
        opt.disabled = !!slot.disabled || !!day.full;
        sel.appendChild(opt);
        if (!opt.disabled) added += 1;
      });
    });
    if (!added) {
      var empty = document.createElement("option");
      empty.value = "";
      empty.textContent = "今天和明天已无可约时段";
      sel.appendChild(empty);
    } else if (prev) {
      for (var i = 0; i < sel.options.length; i++) {
        if (sel.options[i].value === prev && !sel.options[i].disabled) {
          sel.selectedIndex = i;
          break;
        }
      }
    }
    updateDialogMeter();
  }

  function dayByDate(date) {
    var days = schedule && schedule.days || [];
    for (var i = 0; i < days.length; i++) {
      if (days[i].date === date) return days[i];
    }
    return null;
  }

  function updateDialogMeter() {
    var el = document.getElementById("dialog-meter");
    var sel = document.getElementById("f-slot");
    if (!el || !sel) return;
    var date = (sel.value || "").split("|")[0];
    el.innerHTML = meterHtml(dayByDate(date) || (schedule && schedule.days && schedule.days[0]));
  }

  function loadSchedule() {
    if (previewMode) {
      showPreview();
      return Promise.resolve();
    }
    return fetchJson("/api/public/schedule").then(function (res) {
      if (!res.ok) throw new Error("schedule");
      schedule = res.data;
      renderHomeMeter();
      fillSlots();
    }).catch(function (err) {
      if (err && err.message === "preview") {
        showPreview();
        return;
      }
      var el = document.getElementById("home-meter");
      if (el) el.innerHTML = '<span class="count">今日名额暂时无法读取，介绍内容仍然有效</span>';
    });
  }

  if (previewMode) {
    showPreview();
  } else {
    fetchJson("/api/public/site").then(function (res) {
      if (res.ok) applySite(res.data);
    }).catch(function (err) {
      if (err && err.message === "preview") showPreview();
    });
    loadSchedule();
  }

  function openDialog(id) {
    var dialog = document.getElementById(id);
    if (!dialog) return;
    lastFocus = document.activeElement;
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    document.body.classList.add("modal-open");
    var focusable = dialog.querySelector("input, select, textarea, button:not([data-close])");
    if (focusable) focusable.focus();
  }

  function closeDialog(dialog) {
    if (!dialog) return;
    if (typeof dialog.close === "function" && dialog.open) dialog.close();
    else dialog.removeAttribute("open");
    document.body.classList.remove("modal-open");
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }

  function resetApptForm() {
    var fields = document.getElementById("appt-form-fields");
    var success = document.getElementById("appt-success");
    var form = document.getElementById("appt-form");
    if (fields) fields.hidden = false;
    if (success) success.hidden = true;
    if (form) form.reset();
    var submit = document.getElementById("appt-submit");
    if (submit) submit.disabled = false;
    loadSchedule();
  }

  document.querySelectorAll("[data-open]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var id = btn.getAttribute("data-open");
      if (id === "dialog-appt") resetApptForm();
      openDialog(id);
    });
  });
  document.querySelectorAll("[data-close]").forEach(function (btn) {
    btn.addEventListener("click", function () { closeDialog(btn.closest("dialog")); });
  });
  document.querySelectorAll("dialog").forEach(function (dialog) {
    dialog.addEventListener("click", function (event) {
      if (event.target === dialog) closeDialog(dialog);
    });
    dialog.addEventListener("close", function () { document.body.classList.remove("modal-open"); });
  });

  var slot = document.getElementById("f-slot");
  if (slot) slot.addEventListener("change", updateDialogMeter);

  var form = document.getElementById("appt-form");
  if (form) {
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      if (previewMode) {
        showPreview();
        toast(PREVIEW_NOTE);
        return;
      }
      var name = (form.name.value || "").trim();
      var phone = (form.phone.value || "").replace(/\D/g, "");
      var biz = form.biz.value;
      var raw = form.slot.value || "";
      var parts = raw.split("|");
      var note = (form.note.value || "").trim();
      if (name.length < 2) { toast("请填写 2–20 字的姓名"); return; }
      if (!/^1\d{10}$/.test(phone)) { toast("请填写 11 位大陆手机号"); return; }
      if (parts.length !== 2 || !parts[0] || !parts[1]) { toast("请选择仍可预约的时段"); return; }
      var submit = document.getElementById("appt-submit");
      if (submit) submit.disabled = true;
      fetchJson("/api/public/appointments", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: name,
          phone: phone,
          biz: biz,
          note: note,
          slotDate: parts[0],
          slotLabel: parts[1]
        })
      }).then(function (res) {
        if (!res.ok) {
          toast((res.data && res.data.error) || "提交失败，请稍后重试");
          if (res.data && res.data.schedule) {
            schedule = res.data.schedule;
            renderHomeMeter();
            fillSlots();
          } else {
            loadSchedule();
          }
          if (submit) submit.disabled = false;
          return;
        }
        if (res.data.schedule) schedule = res.data.schedule;
        renderHomeMeter();
        document.getElementById("appt-form-fields").hidden = true;
        document.getElementById("appt-success").hidden = false;
        document.getElementById("appt-success-text").textContent =
          name + "，已登记 " + parts[0] + " " + parts[1] + "，事项是" + biz + "。当前状态：待联系。";
        document.getElementById("appt-code").textContent = res.data.code;
        var link = document.getElementById("appt-query-link");
        if (link) link.setAttribute("href", "query.html?code=" + encodeURIComponent(res.data.code));
        if (submit) submit.disabled = false;
      }).catch(function (err) {
        if (err && err.message === "preview") showPreview();
        toast(err && err.message === "preview" ? PREVIEW_NOTE : "网络异常，预约可能没有保存");
        if (submit) submit.disabled = false;
      });
    });
  }

  var again = document.getElementById("appt-again");
  if (again) again.addEventListener("click", resetApptForm);

  var copyBtn = document.getElementById("copy-addr");
  if (copyBtn) {
    copyBtn.addEventListener("click", function () {
      var text = copyBtn.getAttribute("data-copy-addr") || "";
      if (!text) { toast("地址还是待补充"); return; }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () { toast("已复制地址"); }).catch(function () {
          toast("请长按地址手动复制");
        });
      } else {
        toast("请长按地址手动复制");
      }
    });
  }

  document.querySelectorAll(".shot").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var full = document.getElementById("photo-full");
      var cap = document.getElementById("photo-cap");
      if (!full) return;
      full.src = btn.getAttribute("data-full");
      full.alt = btn.getAttribute("data-cap") || "实拍";
      full.className = btn.getAttribute("data-crop") === "top" ? "crop-top" : "";
      if (cap) cap.textContent = btn.getAttribute("data-cap") || "实拍";
      openDialog("dialog-photo");
    });
  });

  var faqItems = Array.prototype.slice.call(document.querySelectorAll(".faq-item"));
  faqItems.forEach(function (item, index) {
    var button = item.querySelector(".faq-q");
    if (!button) return;
    button.setAttribute("aria-expanded", "false");
    button.addEventListener("click", function () {
      var open = !item.classList.contains("is-open");
      faqItems.forEach(function (other) {
        other.classList.remove("is-open");
        var otherBtn = other.querySelector(".faq-q");
        if (otherBtn) otherBtn.setAttribute("aria-expanded", "false");
      });
      if (open) {
        item.classList.add("is-open");
        button.setAttribute("aria-expanded", "true");
      }
    });
    button.addEventListener("keydown", function (event) {
      var next = null;
      if (event.key === "ArrowDown") next = faqItems[(index + 1) % faqItems.length];
      if (event.key === "ArrowUp") next = faqItems[(index - 1 + faqItems.length) % faqItems.length];
      if (next) {
        event.preventDefault();
        next.querySelector(".faq-q").focus();
      }
    });
  });

  var spyLinks = Array.prototype.slice.call(document.querySelectorAll("[data-spy]"));
  function onScroll() {
    var mark = window.scrollY + 96;
    var current = "";
    spyLinks.forEach(function (link) {
      var id = (link.getAttribute("href") || "").replace("#", "");
      var section = document.getElementById(id);
      if (section && section.offsetTop <= mark) current = id;
    });
    spyLinks.forEach(function (link) {
      link.classList.toggle("is-active", link.getAttribute("href") === "#" + current);
    });
  }
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();
})();
