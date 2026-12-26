/* Yönetici paneli: giriş, botlar, ELO bombası, ayarlar, oyunlar */
(function () {
  "use strict";
  const { sfx, toast } = window.KS;

  const gate = document.getElementById("gate");
  const nameInput = document.getElementById("nameInput");
  const passInput = document.getElementById("passInput");
  const eyeBtn = document.getElementById("eyeBtn");
  const passError = document.getElementById("passError");
  const loginBtn = document.getElementById("loginBtn");
  const wrap = document.getElementById("adminWrap");
  const logoutBtn = document.getElementById("logoutBtn");
  const adminWho = document.getElementById("adminWho");
  const soundBtn = document.getElementById("soundBtn");

  let token = sessionStorage.getItem("ks_admin_token") || "";
  let realPass = "";
  let visible = false;
  let current = null;

  soundBtn.addEventListener("click", function () {
    const muted = sfx.toggle();
    soundBtn.textContent = muted ? "🔇 Ses kapalı" : "🔊 Ses";
  });
  if (sfx.isMuted()) soundBtn.textContent = "🔇 Ses kapalı";

  /* ---------------- Şifre alanı ---------------- */
  passInput.setAttribute("type", "text");
  passInput.setAttribute("autocomplete", "off");
  // Telefon klavyeleri ilk harfi büyütmesin, kelimeyi düzeltmesin.
  passInput.setAttribute("autocapitalize", "off");
  passInput.setAttribute("autocorrect", "off");
  if (nameInput) {
    nameInput.setAttribute("autocapitalize", "off");
    nameInput.setAttribute("autocorrect", "off");
  }

  function paintMask() {
    if (visible) {
      passInput.value = realPass;
      passInput.classList.remove("masked");
      eyeBtn.textContent = "🙈";
      eyeBtn.title = "Şifreyi gizle";
    } else {
      passInput.value = "#".repeat(realPass.length);
      passInput.classList.add("masked");
      eyeBtn.textContent = "👁️";
      eyeBtn.title = "Şifreyi göster";
    }
  }

  passInput.addEventListener("input", function () {
    const v = passInput.value;
    if (visible) {
      realPass = v;
      return;
    }
    let i = 0;
    while (i < v.length && v[i] === "#" && i < realPass.length) i++;
    const appended = v.slice(i);
    realPass = realPass.slice(0, i) + appended;
    passInput.value = "#".repeat(realPass.length);
    passInput.setSelectionRange(passInput.value.length, passInput.value.length);
  });

  passInput.addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      event.preventDefault();
      login();
    }
  });

  if (nameInput) {
    nameInput.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        passInput.focus();
      }
    });
  }

  eyeBtn.addEventListener("click", function () {
    visible = !visible;
    paintMask();
    sfx.click();
    passInput.focus();
    passInput.setSelectionRange(passInput.value.length, passInput.value.length);
  });

  /* ---------------- API ---------------- */
  async function api(path, body) {
    const opts = {
      method: body === undefined ? "GET" : "POST",
      headers: { "X-Admin-Token": token },
    };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    try {
      const r = await fetch(path, opts);
      const data = await r.json();
      if (r.status === 401 && path !== "/api/admin/login") {
        showGate("Oturum düştü. Tekrar giriş yap.");
      }
      return data;
    } catch (err) {
      return { ok: false, error: "Bağlantı koptu." };
    }
  }

  async function login() {
    passError.textContent = "";
    if (!realPass) {
      passError.textContent = "Şifre boş olamaz.";
      return;
    }
    loginBtn.disabled = true;
    const adminName = (nameInput && nameInput.value.trim()) || "Admin";
    const res = await api("/api/admin/login", { name: adminName, password: realPass });
    loginBtn.disabled = false;
    if (!res.ok) {
      passError.textContent = res.error || "Şifre yanlış.";
      gate.querySelector(".dialog").classList.remove("shake");
      void gate.querySelector(".dialog").offsetWidth;
      gate.querySelector(".dialog").classList.add("shake");
      sfx.lose();
      return;
    }
    token = res.token;
    sessionStorage.setItem("ks_admin_token", token);
    realPass = "";
    visible = false;
    paintMask();
    gate.classList.remove("open");
    sfx.win();
    loadState();
  }

  function showGate(message) {
    gate.classList.add("open");
    wrap.hidden = true;
    logoutBtn.hidden = true;
    adminWho.textContent = "Yetkisiz";
    passError.textContent = message || "";
    setTimeout(function () { passInput.focus(); }, 50);
  }

  loginBtn.addEventListener("click", login);

  logoutBtn.addEventListener("click", async function () {
    await api("/api/admin/logout", {});
    token = "";
    sessionStorage.removeItem("ks_admin_token");
    showGate("Çıkış yapıldı.");
  });

  async function loadState() {
    const res = await api("/api/admin/state");
    if (!res.ok) return;
    current = res;
    gate.classList.remove("open");
    wrap.hidden = false;
    logoutBtn.hidden = false;
    adminWho.textContent = "● Yönetici";
    renderAll(res);
  }

  /* ---------------- Biçimleme ---------------- */
  function esc(v) {
    return String(v === null || v === undefined ? "" : v)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function fmtUptime(sec) {
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    if (h) return h + " sa " + m + " dk";
    if (m) return m + " dk " + s + " sn";
    return s + " sn";
  }

  function fmtTime(ts) {
    const d = new Date(ts * 1000);
    const pad = function (n) { return String(n).padStart(2, "0"); };
    return pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds());
  }

  const MODE_NAMES = { learn: "Öğren", bot: "Bot", card: "Kartlı", classic: "Klasik", mega: "MEGA", enhanced: "Güçlendirilmiş" };

  /* ---------------- Çizim ---------------- */
  function renderAll(data) {
    renderStats(data);
    renderEloBtn(data);
    renderSettings(data);
    renderBots(data);
    renderLearn(data);
    renderTimes(data);
    renderFirewall(data);
    renderAccounts(data);
    renderGames(data);
    document.getElementById("passNote").textContent = data.password_default
      ? "Şifre hâlâ varsayılan. Değiştirmek istersen yukarıdaki alanı kullan."
      : "Şifre değiştirildi. (Sunucu yeniden başlayınca varsayılana döner.)";
  }

  function renderStats(data) {
    const s = data.stats;
    const cards = [
      ["Çalışma süresi", fmtUptime(s.uptime), "⏱"],
      ["Aktif oyun", s.active_games, "🎮"],
      ["Bellekteki oyun", s.games_in_memory, "🗂"],
      ["Açılan oyun", s.games_created, "🚀"],
      ["Yapılan hamle", s.moves, "♟"],
      ["Bot hamlesi", s.bot_moves, "🤖"],
      ["Ziyaret", s.visits, "👀"],
      ["Port", s.port, "🔌"],
    ];
    document.getElementById("adminStats").innerHTML = cards.map(function (c) {
      return '<div class="stat-card"><span>' + c[2] + " " + c[0] + "</span><b>" + c[1] + "</b></div>";
    }).join("") +
      '<div class="stat-card ' + (data.elo_one ? "warn-card" : "") + '"><span>⚡ ELO durumu</span><b>' +
      (data.elo_one ? "TÜM BOTLAR 1 ELO" : "Normal") + "</b></div>";
  }

  function renderEloBtn(data) {
    const btn = document.getElementById("eloOneBtn");
    btn.textContent = data.elo_one ? "Eski ELO değerlerine dön" : "ELO'ları 1'e çek";
    btn.classList.toggle("danger", !!data.elo_one);
    btn.dataset.on = data.elo_one ? "1" : "0";
  }

  document.getElementById("eloOneBtn").addEventListener("click", async function () {
    const res = await api("/api/admin/elo-one", {});
    if (!res.ok) { toast(res.error || "Olmadı."); return; }
    current = res.state;
    renderAll(res.state);
    sfx.bill();
    toast(res.elo_one ? "Bütün botlar artık 1 ELO. Ezmek serbest." : "Botlar eski ELO değerlerine döndü.");
  });

  function renderSettings(data) {
    document.getElementById("announceInput").value = data.announcement || "";
    document.getElementById("maintenanceInput").checked = !!data.maintenance;
    const modes = data.all_modes || [];
    document.getElementById("lockedModes").innerHTML = modes.map(function (m) {
      const on = (data.locked_modes || []).indexOf(m) >= 0;
      return '<label class="admin-check"><input type="checkbox" data-lock="' + m + '" ' + (on ? "checked" : "") + "> " +
        (MODE_NAMES[m] || m) + " kapalı</label>";
    }).join("");
  }

  document.getElementById("saveSettings").addEventListener("click", async function () {
    const locked = Array.from(document.querySelectorAll("[data-lock]"))
      .filter(function (i) { return i.checked; }).map(function (i) { return i.dataset.lock; });
    const res = await api("/api/admin/settings", {
      announcement: document.getElementById("announceInput").value,
      maintenance: document.getElementById("maintenanceInput").checked,
      locked_modes: locked,
    });
    if (!res.ok) { toast(res.error || "Kaydedilemedi."); return; }
    current = res.state;
    renderAll(res.state);
    toast("Ayarlar kaydedildi.");
    sfx.click();
  });

  function renderBots(data) {
    const wrapEl = document.getElementById("botTable");
    wrapEl.innerHTML = '<table class="admin-table"><thead><tr>' +
      "<th>Bot</th><th>ELO</th><th>Depth</th><th>Random</th><th>Spread</th><th>Görünen ad</th><th>Şu anki ELO</th><th></th></tr></thead><tbody>" +
      data.bots.map(function (b) {
        const cfg = Object.assign({}, b.base_cfg, b.override);
        const effective = b.effective;
        return '<tr data-bot="' + b.id + '">' +
          "<td><b>" + esc(b.name) + "</b>" + (Object.keys(b.override || {}).length ? ' <span class="tag-edited">düzenlendi</span>' : "") + "</td>" +
          '<td><input type="number" data-f="elo" value="' + esc(b.override.elo !== undefined ? b.override.elo : (b.elo === null ? "" : b.elo)) + '" min="1" max="4000" placeholder="gizli"' + (b.elo === null ? " disabled" : "") + "></td>" +
          '<td><input type="number" data-f="depth" value="' + esc(cfg.depth) + '" min="1" max="8"></td>' +
          '<td><input type="number" data-f="random" value="' + esc(cfg.random) + '" min="0" max="1" step="0.01"></td>' +
          '<td><input type="number" data-f="spread" value="' + esc(cfg.spread) + '" min="0" max="2000" step="5"></td>' +
          '<td><input type="text" data-f="name" value="' + esc(b.override.name !== undefined ? b.override.name : b.name) + '" maxlength="60"></td>' +
          '<td><span class="elo-chip' + (effective.elo === 1 ? " one" : "") + '">' + (effective.elo === null ? "???" : effective.elo) + "</span></td>" +
          '<td class="row-actions"><button class="btn small" data-act="save-bot" type="button">Kaydet</button>' +
          '<button class="btn small secondary" data-act="reset-bot" type="button">Sıfırla</button></td>' +
          "</tr>";
      }).join("") +
      "</tbody></table>";
  }

  function readRow(row) {
    const out = {};
    row.querySelectorAll("[data-f]").forEach(function (input) {
      if (input.disabled) return;
      out[input.dataset.f] = input.type === "number" ? Number(input.value) : input.value;
    });
    return out;
  }

  document.getElementById("botTable").addEventListener("click", async function (event) {
    const btn = event.target.closest("button[data-act]");
    if (!btn) return;
    const row = btn.closest("tr");
    const botId = row.dataset.bot;
    if (btn.dataset.act === "save-bot") {
      const res = await api("/api/admin/bots", Object.assign({ id: botId }, readRow(row)));
      if (!res.ok) { toast(res.error || "Kaydedilemedi."); return; }
      current = res.state;
      renderAll(res.state);
      toast(botId + " güncellendi.");
      sfx.click();
    } else if (btn.dataset.act === "reset-bot") {
      const res = await api("/api/admin/bots", { id: "none", reset: true, target: botId });
      if (!res.ok) { toast(res.error || "Sıfırlanamadı."); return; }
      current = res.state;
      renderAll(res.state);
      toast(botId + " varsayılana döndü.");
    }
  });

  function renderLearn(data) {
    document.getElementById("learnTable").innerHTML =
      '<table class="admin-table"><thead><tr><th>Seviye</th><th>Ad</th><th>Depth</th><th>Random</th><th>Spread</th><th></th></tr></thead><tbody>' +
      data.learn.map(function (l) {
        const cfg = Object.assign({}, l.base_cfg, l.override);
        return '<tr data-learn="' + l.elo + '">' +
          "<td><b>" + (data.elo_one ? "1" : l.elo) + " ELO</b></td>" +
          '<td><input type="text" data-f="name" value="' + esc(l.override.name !== undefined ? l.override.name : l.name) + '" maxlength="60"></td>' +
          '<td><input type="number" data-f="depth" value="' + esc(cfg.depth) + '" min="1" max="8"></td>' +
          '<td><input type="number" data-f="random" value="' + esc(cfg.random) + '" min="0" max="1" step="0.01"></td>' +
          '<td><input type="number" data-f="spread" value="' + esc(cfg.spread) + '" min="0" max="2000" step="5"></td>' +
          '<td class="row-actions"><button class="btn small" data-act="save-learn" type="button">Kaydet</button>' +
          '<button class="btn small secondary" data-act="reset-learn" type="button">Sıfırla</button></td>' +
          "</tr>";
      }).join("") +
      "</tbody></table>";
  }

  document.getElementById("learnTable").addEventListener("click", async function (event) {
    const btn = event.target.closest("button[data-act]");
    if (!btn) return;
    const row = btn.closest("tr");
    const level = row.dataset.learn;
    if (btn.dataset.act === "save-learn") {
      const res = await api("/api/admin/bots", Object.assign({ id: "learn", level: level }, readRow(row)));
      if (!res.ok) { toast(res.error || "Kaydedilemedi."); return; }
      current = res.state;
      renderAll(res.state);
      toast("Seviye " + level + " güncellendi.");
    } else {
      const res = await api("/api/admin/bots", { id: "none", reset: true, target: level });
      if (!res.ok) { toast(res.error || "Sıfırlanamadı."); return; }
      current = res.state;
      renderAll(res.state);
    }
  });

  function renderTimes(data) {
    document.getElementById("probeLabel").textContent = data.probe_max;
    document.getElementById("probeInput").value = data.probe_max;
    document.getElementById("timeTable").innerHTML =
      '<table class="admin-table"><thead><tr><th>Sınıf</th><th>Anlamı</th><th>Düşünme max (sn)</th><th>Değerlendirme max (sn)</th></tr></thead><tbody>' +
      data.time_classes.map(function (c) {
        return '<tr data-cls="' + esc(c.key) + '">' +
          "<td><b>" + esc(c.key) + "</b></td><td>" + esc(c.label) + "</td>" +
          '<td><input type="number" data-f="think_max" value="' + esc(c.think_max) + '" min="1" max="600" step="1"></td>' +
          '<td><input type="number" data-f="eval_max" value="' + esc(c.eval_max) + '" min="1" max="600" step="1"></td>' +
          "</tr>";
      }).join("") +
      "</tbody></table>";
  }

  document.getElementById("saveTimes").addEventListener("click", async function () {
    const rows = Array.from(document.querySelectorAll("#timeTable tbody tr"));
    const time_classes = rows.map(function (row) {
      return {
        think_max: Number(row.querySelector('[data-f="think_max"]').value),
        eval_max: Number(row.querySelector('[data-f="eval_max"]').value),
      };
    });
    const res = await api("/api/admin/settings", {
      time_classes: time_classes,
      probe_max: Number(document.getElementById("probeInput").value),
    });
    if (!res.ok) { toast(res.error || "Kaydedilemedi."); return; }
    current = res.state;
    renderAll(res.state);
    toast("Süreler kaydedildi.");
  });

  function renderGames(data) {
    const games = data.games || [];
    document.getElementById("gameTable").innerHTML =
      '<table class="admin-table"><thead><tr><th>Mod</th><th>Hamle</th><th>Durum</th><th>Başlangıç</th><th></th></tr></thead><tbody>' +
      (games.length ? games.map(function (g) {
        return '<tr data-game="' + esc(g.id) + '">' +
          "<td>" + (MODE_NAMES[g.mode] || g.mode) + "</td>" +
          "<td>" + g.moves + "</td>" +
          "<td>" + (g.finished ? "Bitti · " + esc(g.result || "") : (g.bot_thinking ? "Bot düşünüyor…" : "Devam ediyor")) + "</td>" +
          "<td>" + fmtTime(g.created) + "</td>" +
          '<td class="row-actions"><button class="btn small danger" data-act="kick" type="button">Kapat</button></td>' +
          "</tr>";
      }).join("") : '<tr><td colspan="5" class="empty">Bellekte oyun yok.</td></tr>') +
      "</tbody></table>";
  }

  document.getElementById("gameTable").addEventListener("click", async function (event) {
    const btn = event.target.closest('button[data-act="kick"]');
    if (!btn) return;
    const id = btn.closest("tr").dataset.game;
    const res = await api("/api/admin/kick", { game_id: id });
    if (!res.ok) { toast(res.error || "Kapatılamadı."); return; }
    current = res.state;
    renderAll(res.state);
  });

  document.getElementById("clearFinished").addEventListener("click", async function () {
    const res = await api("/api/admin/clear-games", { all: false });
    if (!res.ok) return;
    current = res.state;
    renderAll(res.state);
    toast("Bitmiş oyunlar temizlendi.");
  });

  document.getElementById("clearAll").addEventListener("click", async function () {
    if (!window.confirm("Bütün oyunlar silinecek. Emin misin?")) return;
    const res = await api("/api/admin/clear-games", { all: true });
    if (!res.ok) return;
    current = res.state;
    renderAll(res.state);
    toast("Bütün oyunlar silindi.");
  });

  document.getElementById("savePass").addEventListener("click", async function () {
    const input = document.getElementById("newPass");
    const value = input.value;
    if (value.length < 4) {
      toast("Şifre en az 4 karakter olmalı.");
      return;
    }
    const res = await api("/api/admin/settings", { password: value });
    if (!res.ok) {
      toast(res.error || "Şifre değiştirilemedi.");
      return;
    }
    input.value = "";
    current = res.state;
    renderAll(res.state);
    toast("Şifre değiştirildi.");
  });

  document.getElementById("resetAll").addEventListener("click", async function () {
    if (!window.confirm("Bütün yönetici ayarları sıfırlanacak. Emin misin?")) return;
    const res = await api("/api/admin/reset", {});
    if (!res.ok) return;
    current = res.state;
    renderAll(res.state);
    toast("Ayarlar sıfırlandı.");
  });

  /* ---------------- Firewall ---------------- */
  function renderFirewall(data) {
    const fw = data.firewall;
    if (!fw) return;
    document.getElementById("fwEnabled").checked = !!fw.enabled;
    document.getElementById("fwState").textContent = fw.enabled ? "● Aktif — kurallar uygulanıyor" : "○ Kapalı — kimse engellenmiyor";
    document.getElementById("fwState").className = "fw-state" + (fw.enabled ? " on" : "");
    const botSel = document.getElementById("fwBot");
    const curBot = botSel.value;
    botSel.innerHTML = (fw.bot_choices || []).map(function (b) {
      return '<option value="' + esc(b) + '">' + esc(b) + "</option>";
    }).join("");
    if (curBot) botSel.value = curBot;
    const osSel = document.getElementById("fwOs");
    const curOs = osSel.value;
    osSel.innerHTML = (fw.os_choices || []).map(function (o) {
      return '<option value="' + esc(o) + '">' + esc(o) + "</option>";
    }).join("");
    if (curOs) osSel.value = curOs;

    const rows = [];
    Object.keys(fw.ips || {}).forEach(function (ip) {
      rows.push({ kind: "ip", label: "İP", key: ip, reason: fw.ips[ip] });
    });
    Object.keys(fw.bots || {}).forEach(function (b) {
      rows.push({ kind: "bot", label: "Tarayıcı", key: b, reason: fw.bots[b] });
    });
    Object.keys(fw.os || {}).forEach(function (o) {
      rows.push({ kind: "os", label: "İşletim sistemi", key: o, reason: fw.os[o] });
    });
    document.getElementById("fwRules").innerHTML =
      '<table class="admin-table"><thead><tr><th>Tür</th><th>Değer</th><th>Yasak nedeni</th><th></th></tr></thead><tbody>' +
      (rows.length ? rows.map(function (r) {
        return "<tr><td>" + r.label + "</td><td><b>" + esc(r.key) + "</b></td><td>" + esc(r.reason) + "</td>" +
          '<td class="row-actions"><button class="btn small danger" data-fw-remove="' + esc(r.kind) + '" data-fw-key="' + esc(r.key) + '" type="button">Kaldır</button></td></tr>';
      }).join("") : '<tr><td colspan="4" class="empty">Henüz kural yok.</td></tr>') +
      "</tbody></table>";

    const blocked = fw.blocked || [];
    document.getElementById("fwBlocked").innerHTML =
      '<table class="admin-table"><thead><tr><th>Saat</th><th>IP</th><th>İşletim sistemi</th><th>Tarayıcı</th><th>Kural</th><th>Neden</th><th>Yol</th></tr></thead><tbody>' +
      (blocked.length ? blocked.slice().reverse().map(function (b) {
        return "<tr><td>" + fmtTime(b.time) + "</td><td>" + esc(b.ip) + "</td><td>" + esc(b.os) + "</td><td>" + esc(b.bot) +
          "</td><td>" + esc(b.rule) + "</td><td>" + esc(b.reason) + "</td><td>" + esc(b.path) + "</td></tr>";
      }).join("") : '<tr><td colspan="7" class="empty">Henüz engellenen kimse yok.</td></tr>') +
      "</tbody></table>";
  }

  async function fwCall(payload, okMsg) {
    const res = await api("/api/admin/firewall", payload);
    if (!res.ok) { toast(res.error || "İşlem olmadı."); return; }
    if (current) current.firewall = res.firewall;
    renderFirewall({ firewall: res.firewall });
    if (okMsg) toast(okMsg);
    sfx.click();
  }

  document.getElementById("fwEnabled").addEventListener("change", function (e) {
    fwCall({ action: "toggle", enabled: e.target.checked }, e.target.checked ? "Firewall açıldı." : "Firewall kapatıldı.");
  });
  document.getElementById("fwAddIp").addEventListener("click", function () {
    const ip = document.getElementById("fwIp").value.trim();
    if (!ip) { toast("İP adresi yaz."); return; }
    const reason = document.getElementById("fwIpReason").value.trim();
    fwCall({ action: "add_ip", ip: ip, reason: reason }, "İP ban eklendi: " + ip);
    document.getElementById("fwIp").value = "";
    document.getElementById("fwIpReason").value = "";
  });
  document.getElementById("fwAddBot").addEventListener("click", function () {
    const bot = document.getElementById("fwBot").value;
    const reason = document.getElementById("fwBotReason").value.trim();
    fwCall({ action: "add_bot", bot: bot, reason: reason }, "Tarayıcı yasağı eklendi: " + bot);
    document.getElementById("fwBotReason").value = "";
  });
  document.getElementById("fwAddOs").addEventListener("click", function () {
    const os = document.getElementById("fwOs").value;
    const reason = document.getElementById("fwOsReason").value.trim();
    fwCall({ action: "add_os", os: os, reason: reason }, "İşletim sistemi yasağı eklendi: " + os);
    document.getElementById("fwOsReason").value = "";
  });
  document.getElementById("fwRules").addEventListener("click", function (e) {
    const btn = e.target.closest("[data-fw-remove]");
    if (!btn) return;
    fwCall({ action: "remove", kind: btn.dataset.fwRemove, key: btn.dataset.fwKey }, "Kural kaldırıldı: " + btn.dataset.fwKey);
  });
  document.getElementById("fwClearBlocked").addEventListener("click", function () {
    fwCall({ action: "clear_blocked" }, "Engel kayıtları temizlendi.");
  });
  document.getElementById("fwClearAll").addEventListener("click", function () {
    if (!window.confirm("Bütün firewall kuralları silinecek. Emin misin?")) return;
    fwCall({ action: "clear" }, "Bütün kurallar silindi.");
  });

  /* ---------------- Hesaplar ---------------- */
  const ACC_OPEN = {};

  function accEvent(ev) {
    return { register: "Kayıt", login: "Giriş", visit: "Ziyaret" }[ev] || ev || "?";
  }

  function fmtDate(ts, withTime) {
    if (!ts) return "—";
    const d = new Date(ts * 1000);
    const pad = function (n) { return String(n).padStart(2, "0"); };
    const date = pad(d.getDate()) + "." + pad(d.getMonth() + 1) + "." + d.getFullYear();
    if (!withTime) return date;
    return date + " " + pad(d.getHours()) + ":" + pad(d.getMinutes());
  }

  function renderAccounts(data) {
    const list = data.accounts || [];
    const summary = document.getElementById("accSummary");
    const totalGames = list.reduce(function (s, a) { return s + (a.games || 0); }, 0);
    const locked = list.filter(function (a) { return a.locked; }).length;
    summary.innerHTML =
      '<span class="acc-pill">👥 ' + list.length + ' hesap</span>' +
      '<span class="acc-pill">🎮 ' + totalGames + ' başlatılan oyun</span>' +
      '<span class="acc-pill">🔒 ' + locked + ' kilitli</span>';
    const table = document.getElementById("accountTable");
    if (!list.length) {
      table.innerHTML = '<div class="empty" style="padding:14px;color:var(--muted)">Henüz kayıtlı hesap yok.</div>';
      return;
    }
    function chips(arr, empty) {
      if (!arr || !arr.length) return '<span class="acc-none">' + empty + "</span>";
      return arr.map(function (v) { return '<span class="acc-chip">' + esc(v) + "</span>"; }).join("");
    }
    let html = '<table class="admin-table acc-admin-table"><thead><tr>' +
      "<th>Takma ad</th><th>E-mail</th><th>Kayıt</th><th>Son giriş</th><th>Giriş</th><th>Oyun</th><th>İP / Sistem / Tarayıcı</th><th>Durum</th><th></th></tr></thead><tbody>";
    list.forEach(function (a) {
      const open = !!ACC_OPEN[a.id];
      html += '<tr data-acc="' + esc(a.id) + '" class="' + (open ? "acc-open" : "") + '">' +
        "<td><b>" + esc(a.nickname) + "</b></td>" +
        "<td>" + esc(a.email) + "</td>" +
        "<td>" + fmtDate(a.created) + "</td>" +
        "<td>" + fmtDate(a.last_login, true) + "</td>" +
        "<td>" + (a.logins || 0) + "</td>" +
        "<td>" + (a.games || 0) + "</td>" +
        '<td><span class="acc-mini">' + (a.ips || []).length + " İP · " + (a.os || []).length + " sistem · " + (a.browsers || []).length + " tarayıcı</span></td>" +
        "<td>" + (a.locked ? '<span class="acc-state locked">🔒 Kilitli</span>' : '<span class="acc-state">● Aktif</span>') + "</td>" +
        '<td class="row-actions">' +
        '<button class="btn small secondary" data-acc-act="toggle" type="button">' + (open ? "Gizle" : "İncele") + "</button>" +
        '<button class="btn small secondary" data-acc-act="' + (a.locked ? "unlock" : "lock") + '" type="button">' + (a.locked ? "Kilidi aç" : "Kilitle") + "</button>" +
        '<button class="btn small secondary" data-acc-act="reset" type="button">Şifre sıfırla</button>' +
        '<button class="btn small danger" data-acc-act="delete" type="button">Sil</button>' +
        "</td></tr>";
      if (open) {
        const hist = (a.history || []).slice().reverse().slice(0, 10);
        html += '<tr class="acc-detail-row"><td colspan="9"><div class="acc-detail">' +
          '<div class="acc-detail-grid">' +
          "<div><h5>🌐 İP adresleri (" + (a.ips || []).length + ")</h5><div class=\"acc-chips\">" + chips(a.ips, "Kayıt yok.") + "</div></div>" +
          "<div><h5>💻 İşletim sistemleri</h5><div class=\"acc-chips\">" + chips(a.os, "Kayıt yok.") + "</div></div>" +
          "<div><h5>🧭 Tarayıcılar</h5><div class=\"acc-chips\">" + chips(a.browsers, "Kayıt yok.") + "</div></div>" +
          "</div>" +
          (hist.length
            ? '<table class="admin-table acc-hist"><thead><tr><th>Zaman</th><th>Olay</th><th>İP</th><th>Sistem</th><th>Tarayıcı</th></tr></thead><tbody>' +
              hist.map(function (h) {
                return "<tr><td>" + fmtDate(h.time, true) + "</td><td>" + esc(accEvent(h.event)) + "</td><td>" + esc(h.ip) + "</td><td>" + esc(h.os) + "</td><td>" + esc(h.browser) + "</td></tr>";
              }).join("") + "</tbody></table>"
            : "") +
          "</div></td></tr>";
      }
    });
    html += "</tbody></table>";
    table.innerHTML = html;
  }

  document.getElementById("accountTable").addEventListener("click", async function (event) {
    const btn = event.target.closest("button[data-acc-act]");
    if (!btn) return;
    const row = btn.closest("tr[data-acc]");
    if (!row) return;
    const id = row.dataset.acc;
    const act = btn.dataset.accAct;
    if (act === "toggle") {
      ACC_OPEN[id] = !ACC_OPEN[id];
      if (current) renderAccounts(current);
      return;
    }
    if (act === "delete") {
      if (!window.confirm("Bu hesap kalıcı olarak silinecek. Emin misin?")) return;
    }
    const actionMap = { reset: "reset_password" };
    const payload = { action: actionMap[act] || act, id: id };
    if (act === "reset") {
      const pw = window.prompt("Hesap için yeni şifre (en az 6 karakter):");
      if (pw === null) return;
      if (pw.length < 6) { toast("Şifre en az 6 karakter olmalı."); return; }
      payload.password = pw;
    }
    const res = await api("/api/admin/accounts", payload);
    if (!res.ok) { toast(res.error || "İşlem olmadı."); return; }
    if (act === "delete") delete ACC_OPEN[id];
    current = res.state;
    renderAll(res.state);
    const msgs = { lock: "Hesap kilitlendi.", unlock: "Hesabın kilidi açıldı.", delete: "Hesap silindi.", reset: "Şifre sıfırlandı." };
    toast(msgs[act] || "Tamam.");
    sfx.click();
  });

  /* ---------------- Başlangıç ---------------- */
  if (token) {
    gate.classList.remove("open");
    loadState();
  } else {
    showGate("");
  }
})();