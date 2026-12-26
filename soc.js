/* SoC paneli: sistem, trafik, şüpheli IP, kural ve hesap yönetimi */
(function () {
  "use strict";
  const { sfx, toast } = window.KS;

  const gate = document.getElementById("socGate");
  const wrap = document.getElementById("socWrap");
  const who = document.getElementById("socWho");
  const logoutBtn = document.getElementById("socLogout");
  const soundBtn = document.getElementById("soundBtn");
  const loginInput = document.getElementById("socLogin");
  const passInput = document.getElementById("socPass");
  const loginBtn = document.getElementById("socLoginBtn");
  const gateError = document.getElementById("socGateError");

  let data = null;
  let loading = false;
  const ACC_OPEN = {};

  soundBtn.addEventListener("click", function () {
    const muted = sfx.toggle();
    soundBtn.textContent = muted ? "🔇 Ses kapalı" : "🔊 Ses";
  });
  if (sfx.isMuted()) soundBtn.textContent = "🔇 Ses kapalı";

  function esc(v) {
    return String(v === null || v === undefined ? "" : v)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function fmtTime(ts) {
    if (!ts) return "—";
    const d = new Date(ts * 1000);
    const pad = function (n) { return String(n).padStart(2, "0"); };
    return pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds());
  }

  function fmtDate(ts) {
    if (!ts) return "—";
    const d = new Date(ts * 1000);
    const pad = function (n) { return String(n).padStart(2, "0"); };
    return pad(d.getDate()) + "." + pad(d.getMonth() + 1) + "." + d.getFullYear();
  }

  function fmtUptime(sec) {
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    if (h) return h + " sa " + m + " dk";
    if (m) return m + " dk " + s + " sn";
    return s + " sn";
  }

  function meterClass(pct) {
    if (pct >= 85) return " hot";
    if (pct >= 65) return " warn";
    return "";
  }

  async function api(path, body) {
    const opts = { method: body === undefined ? "GET" : "POST", credentials: "same-origin" };
    if (body !== undefined) {
      opts.headers = { "Content-Type": "application/json" };
      opts.body = JSON.stringify(body);
    }
    try {
      const r = await fetch(path, opts);
      return await r.json();
    } catch (err) {
      return { ok: false, error: "Bağlantı koptu." };
    }
  }

  async function act(payload, okMsg) {
    const res = await api("/api/soc/action", payload);
    if (!res.ok) {
      toast(res.error || "İşlem olmadı.");
      sfx.lose();
      return false;
    }
    toast(okMsg || "Tamam.");
    sfx.click();
    load();
    return true;
  }

  /* ---------------- Giriş ---------------- */
  async function doLogin() {
    gateError.textContent = "";
    const login = loginInput.value.trim();
    const password = passInput.value;
    if (!login || !password) {
      gateError.textContent = "Takma ad ve şifre gerekli.";
      return;
    }
    loginBtn.disabled = true;
    const res = await api("/api/account/login", { login: login, password: password, remember: false });
    loginBtn.disabled = false;
    if (!res.ok) {
      gateError.textContent = res.error || "Giriş olmadı.";
      sfx.lose();
      return;
    }
    if (!res.account || res.account.role !== "soc") {
      // Normal hesabın oturumunu bırakma; hemen çıkış yap.
      await api("/api/account/logout", {});
      gateError.textContent = "Bu hesap SoC yetkisine sahip değil.";
      sfx.lose();
      return;
    }
    passInput.value = "";
    sfx.win();
    load();
  }

  loginBtn.addEventListener("click", doLogin);
  passInput.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); doLogin(); } });
  loginInput.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); passInput.focus(); } });

  logoutBtn.addEventListener("click", async function () {
    await api("/api/account/logout", {});
    location.reload();
  });

  /* ---------------- Veri ---------------- */
  async function load() {
    if (loading) return;
    loading = true;
    const res = await api("/api/soc/state");
    loading = false;
    if (!res || !res.ok) {
      data = null;
      wrap.hidden = true;
      logoutBtn.hidden = true;
      who.textContent = "Yetkisiz";
      gate.classList.add("open");
      return;
    }
    data = res;
    gate.classList.remove("open");
    wrap.hidden = false;
    logoutBtn.hidden = false;
    who.textContent = "● " + (res.me && res.me.nickname ? res.me.nickname : "SoC");
    renderAll();
  }

  /* ---------------- Çizim ---------------- */
  function renderAll() {
    renderStats();
    renderBans();
    renderSlow();
    renderAccounts();
    renderBlocked();
    renderSuspicious();
    renderRequests();
    renderLogs();
  }

  function renderStats() {
    const sys = data.system || {};
    const cards = [];
    if (sys.ram) {
      cards.push('<div class="soc-stat"><h3>RAM Kullanımı</h3><b>' + esc(sys.ram.used_mb) + " / " + esc(sys.ram.total_mb) +
        " MB</b><small>%" + esc(sys.ram.percent) + ' dolu</small><div class="soc-meter' + meterClass(sys.ram.percent) +
        '"><i style="width:' + Math.min(100, sys.ram.percent) + '%"></i></div></div>');
    }
    if (sys.cpu) {
      cards.push('<div class="soc-stat"><h3>vCPU Kullanımı</h3><b>%' + esc(sys.cpu.percent) +
        "</b><small>" + esc(sys.cpu.cores) + ' çekirdek</small><div class="soc-meter' + meterClass(sys.cpu.percent) +
        '"><i style="width:' + Math.min(100, sys.cpu.percent) + '%"></i></div></div>');
    }
    if (sys.disk) {
      cards.push('<div class="soc-stat"><h3>Disk Kullanımı</h3><b>' + esc(sys.disk.used_gb) + " / " + esc(sys.disk.total_gb) +
        " GB</b><small>%" + esc(sys.disk.percent) + " dolu · " + esc(sys.disk.free_gb) +
        ' GB boş</small><div class="soc-meter' + meterClass(sys.disk.percent) + '"><i style="width:' +
        Math.min(100, sys.disk.percent) + '%"></i></div></div>');
    }
    cards.push('<div class="soc-stat"><h3>Çalışma Süresi</h3><b>' + fmtUptime(sys.uptime || 0) +
      "</b><small>yük: " + esc((sys.load || []).join(" / ") || "—") + "</small></div>");
    const st = data.stats || {};
    cards.push('<div class="soc-stat"><h3>Aktif Oyun</h3><b>' + esc(st.active_games) + "</b><small>" +
      esc(st.games_created) + " açılan oyun · " + esc(st.visits) + " ziyaret</small></div>");
    document.getElementById("socStats").innerHTML = cards.join("");
  }

  function renderBans() {
    const bans = data.ip_bans || {};
    const keys = Object.keys(bans);
    document.getElementById("socBans").innerHTML =
      '<table class="admin-table"><thead><tr><th>IP</th><th>Yasak nedeni</th><th></th></tr></thead><tbody>' +
      (keys.length ? keys.map(function (ip) {
        return "<tr><td><b>" + esc(ip) + "</b></td><td>" + esc(bans[ip]) + "</td>" +
          '<td class="row-actions"><button class="btn small secondary" data-soc-unban="' + esc(ip) + '" type="button">Kaldır</button></td></tr>';
      }).join("") : '<tr><td colspan="3" class="empty">Henüz IP ban yok.</td></tr>') +
      "</tbody></table>";
  }

  function renderSlow() {
    const ips = data.slow_ips || {};
    const countries = data.slow_countries || {};
    const rows = [];
    Object.keys(ips).forEach(function (ip) {
      rows.push({ kind: "ip", label: "IP", key: ip, sec: ips[ip] });
    });
    Object.keys(countries).forEach(function (cc) {
      rows.push({ kind: "country", label: "Ülke", key: cc, sec: countries[cc] });
    });
    document.getElementById("socSlow").innerHTML =
      '<table class="admin-table"><thead><tr><th>Tür</th><th>Değer</th><th>Gecikme</th><th></th></tr></thead><tbody>' +
      (rows.length ? rows.map(function (r) {
        return "<tr><td>" + r.label + "</td><td><b>" + esc(r.key) + "</b></td><td>" + esc(r.sec) + " sn</td>" +
          '<td class="row-actions"><button class="btn small secondary" data-soc-uns-low="' + esc(r.kind) + '" data-soc-uns-low-key="' + esc(r.key) +
          '" type="button">Kaldır</button></td></tr>';
      }).join("") : '<tr><td colspan="4" class="empty">Yavaşlatma kuralı yok.</td></tr>') +
      "</tbody></table>";
  }

  function chips(arr, empty) {
    if (!arr || !arr.length) return '<span class="acc-none">' + empty + "</span>";
    return arr.map(function (v) { return '<span class="acc-chip">' + esc(v) + "</span>"; }).join("");
  }

  function renderAccounts() {
    const list = data.accounts || [];
    const summary = document.getElementById("socAccSummary");
    const totalGames = list.reduce(function (s, a) { return s + (a.games || 0); }, 0);
    summary.innerHTML =
      '<span class="acc-pill">👥 ' + list.length + ' hesap</span>' +
      '<span class="acc-pill">🎮 ' + totalGames + ' başlatılan oyun</span>' +
      '<span class="acc-pill">🚫 ' + Object.keys(data.blocked_emails || {}).length + ' engelli e-posta</span>';
    const table = document.getElementById("socAccounts");
    if (!list.length) {
      table.innerHTML = '<div class="empty" style="padding:14px;color:var(--muted)">Henüz kayıtlı hesap yok.</div>';
      return;
    }
    let html = '<table class="admin-table acc-admin-table"><thead><tr>' +
      "<th>Takma ad</th><th>E-mail</th><th>Şifre</th><th>Kayıt</th><th>Son giriş</th><th>İP / Sistem / Tarayıcı</th><th></th></tr></thead><tbody>";
    list.forEach(function (a) {
      const open = !!ACC_OPEN[a.id];
      html += '<tr data-soc-acc="' + esc(a.id) + '" class="' + (open ? "acc-open" : "") + '">' +
        "<td><b>" + esc(a.nickname) + "</b></td>" +
        "<td>" + esc(a.email) + "</td>" +
        '<td><span class="soc-pass">' + (a.password ? esc(a.password) : "— (kayıtlı değil)") + "</span></td>" +
        "<td>" + fmtDate(a.created) + "</td>" +
        "<td>" + (a.last_login ? fmtDate(a.last_login) + " " + fmtTime(a.last_login) : "—") + "</td>" +
        '<td><span class="acc-mini">' + (a.ips || []).length + " İP · " + (a.os || []).length + " sistem · " +
        (a.browsers || []).length + " tarayıcı</span></td>" +
        '<td class="row-actions">' +
        '<button class="btn small secondary" data-soc-acc-act="toggle" type="button">' + (open ? "Gizle" : "İncele") + "</button>" +
        '<button class="btn small danger" data-soc-acc-act="delete" type="button">Sil</button>' +
        '<button class="btn small secondary" data-soc-acc-act="block" type="button">E-postayı engelle</button>' +
        "</td></tr>";
      if (open) {
        const hist = (a.history || []).slice().reverse().slice(0, 8);
        html += '<tr class="acc-detail-row"><td colspan="7"><div class="acc-detail">' +
          '<div class="acc-detail-grid">' +
          "<div><h5>🌐 İP adresleri (" + (a.ips || []).length + ')</h5><div class="acc-chips">' + chips(a.ips, "Kayıt yok.") + "</div></div>" +
          "<div><h5>💻 İşletim sistemleri</h5><div class=\"acc-chips\">" + chips(a.os, "Kayıt yok.") + "</div></div>" +
          "<div><h5>🧭 Tarayıcılar</h5><div class=\"acc-chips\">" + chips(a.browsers, "Kayıt yok.") + "</div></div>" +
          "</div>" +
          (hist.length
            ? '<table class="admin-table acc-hist"><thead><tr><th>Zaman</th><th>Olay</th><th>İP</th><th>Sistem</th><th>Tarayıcı</th></tr></thead><tbody>' +
              hist.map(function (h) {
                return "<tr><td>" + fmtDate(h.time) + " " + fmtTime(h.time) + "</td><td>" + esc(h.event) + "</td><td>" +
                  esc(h.ip) + "</td><td>" + esc(h.os) + "</td><td>" + esc(h.browser) + "</td></tr>";
              }).join("") + "</tbody></table>"
            : "") +
          "</div></td></tr>";
      }
    });
    html += "</tbody></table>";
    table.innerHTML = html;
  }

  function renderBlocked() {
    const blocked = data.blocked_emails || {};
    const keys = Object.keys(blocked);
    document.getElementById("socBlocked").innerHTML =
      '<table class="admin-table"><thead><tr><th>E-posta</th><th>Neden</th><th>Zaman</th><th></th></tr></thead><tbody>' +
      (keys.length ? keys.map(function (email) {
        const info = blocked[email] || {};
        return "<tr><td><b>" + esc(email) + "</b></td><td>" + esc(info.reason || "") + "</td><td>" +
          (info.time ? fmtDate(info.time) + " " + fmtTime(info.time) : "—") + "</td>" +
          '<td class="row-actions"><button class="btn small secondary" data-soc-unblock="' + esc(email) + '" type="button">Kaldır</button></td></tr>';
      }).join("") : '<tr><td colspan="4" class="empty">Engellenen e-posta yok.</td></tr>') +
      "</tbody></table>";
  }

  function renderSuspicious() {
    const list = data.suspicious || [];
    const cls = { "yüksek": "high", "orta": "mid", "düşük": "low" };
    document.getElementById("socSuspicious").innerHTML =
      '<table class="admin-table"><thead><tr><th>IP</th><th>Seviye</th><th>Puan</th><th>Nedenler</th><th>1 dk istek</th><th>Toplam</th><th>Son yol</th><th>Ülke / Sistem / Tarayıcı</th><th></th></tr></thead><tbody>' +
      (list.length ? list.map(function (s) {
        return '<tr data-susp-ip="' + esc(s.ip) + '"><td><b>' + esc(s.ip) + "</b></td>" +
          '<td><span class="soc-badge ' + (cls[s.level] || "low") + '">' + esc(s.level) + "</span></td>" +
          "<td>" + esc(s.score) + "</td>" +
          "<td>" + esc((s.reasons || []).join(" • ")) + "</td>" +
          "<td>" + esc(s.hits_1m) + "</td><td>" + esc(s.total) + "</td>" +
          "<td>" + esc(s.last_path) + "</td>" +
          "<td>" + esc([s.country, s.os, s.browser].filter(Boolean).join(" / ") || "—") + "</td>" +
          '<td class="row-actions"><button class="btn small danger" data-susp-ban type="button">Banla</button>' +
          '<button class="btn small secondary" data-susp-slow type="button">Yavaşlat</button></td></tr>';
      }).join("") : '<tr><td colspan="9" class="empty">Şüpheli IP yok.</td></tr>') +
      "</tbody></table>";
  }

  function renderRequests() {
    const list = data.requests || [];
    document.getElementById("socRequests").innerHTML =
      '<table class="admin-table"><thead><tr><th>Saat</th><th>IP</th><th>İstek</th><th>Durum</th><th>Ülke</th><th>Sistem</th><th>Tarayıcı</th><th>Süre</th></tr></thead><tbody>' +
      (list.length ? list.map(function (r) {
        return "<tr><td>" + fmtTime(r.time) + "</td><td>" + esc(r.ip) + "</td><td>" + esc(r.method) + " " + esc(r.path) +
          "</td><td>" + esc(r.status) + "</td><td>" + esc(r.country || "—") + "</td><td>" + esc(r.os || "—") +
          "</td><td>" + esc(r.browser) + "</td><td>" + esc(r.ms) + " ms</td></tr>";
      }).join("") : '<tr><td colspan="8" class="empty">Henüz istek yok.</td></tr>') +
      "</tbody></table>";
  }

  function renderLogs() {
    const list = data.logs || [];
    document.getElementById("socLogs").innerHTML =
      '<table class="admin-table"><thead><tr><th>Zaman</th><th>Yetkili</th><th>İşlem</th><th>Detay</th></tr></thead><tbody>' +
      (list.length ? list.slice().reverse().map(function (l) {
        return "<tr><td>" + fmtDate(l.time) + " " + fmtTime(l.time) + "</td><td>" + esc(l.who) + "</td><td>" + esc(l.action) +
          "</td><td>" + esc(l.detail) + "</td></tr>";
      }).join("") : '<tr><td colspan="4" class="empty">Henüz işlem yok.</td></tr>') +
      "</tbody></table>";
  }

  /* ---------------- Formlar ve butonlar ---------------- */
  document.getElementById("socBanBtn").addEventListener("click", async function () {
    const ip = document.getElementById("socBanIp").value.trim();
    const reason = document.getElementById("socBanReason").value.trim();
    if (!ip) { toast("IP adresi yaz."); return; }
    if (!reason) { toast("Neden yazmalısın."); return; }
    if (await act({ action: "ban_ip", ip: ip, reason: reason }, "IP ban eklendi: " + ip)) {
      document.getElementById("socBanIp").value = "";
      document.getElementById("socBanReason").value = "";
    }
  });

  document.getElementById("socSlowIpBtn").addEventListener("click", async function () {
    const ip = document.getElementById("socSlowIp").value.trim();
    const seconds = Number(document.getElementById("socSlowIpSec").value);
    if (!ip) { toast("IP adresi yaz (veya *)."); return; }
    await act({ action: "slow_ip", ip: ip, seconds: seconds }, "Yavaşlatma eklendi: " + ip);
  });

  document.getElementById("socSlowCountryBtn").addEventListener("click", async function () {
    const country = document.getElementById("socSlowCountry").value.trim().toUpperCase();
    const seconds = Number(document.getElementById("socSlowCountrySec").value);
    if (!country) { toast("Ülke kodu yaz (örn: TR veya *)."); return; }
    await act({ action: "slow_country", country: country, seconds: seconds }, "Yavaşlatma eklendi: " + country);
  });

  document.getElementById("socBlockBtn").addEventListener("click", async function () {
    const email = document.getElementById("socBlockEmail").value.trim();
    const reason = document.getElementById("socBlockReason").value.trim();
    if (!email) { toast("E-posta yaz."); return; }
    if (!reason) { toast("Neden yazmalısın."); return; }
    if (await act({ action: "block_email", email: email, reason: reason }, "E-posta engellendi: " + email)) {
      document.getElementById("socBlockEmail").value = "";
      document.getElementById("socBlockReason").value = "";
    }
  });

  document.getElementById("socBans").addEventListener("click", function (e) {
    const btn = e.target.closest("[data-soc-unban]");
    if (btn) act({ action: "unban_ip", ip: btn.dataset.socUnban }, "Ban kaldırıldı.");
  });

  document.getElementById("socSlow").addEventListener("click", function (e) {
    const btn = e.target.closest("[data-soc-uns-low]");
    if (btn) act({ action: "remove_slow", kind: btn.dataset.socUnsLow, key: btn.dataset.socUnsLowKey }, "Yavaşlatma kaldırıldı.");
  });

  document.getElementById("socBlocked").addEventListener("click", function (e) {
    const btn = e.target.closest("[data-soc-unblock]");
    if (btn) act({ action: "unblock_email", email: btn.dataset.socUnblock }, "E-posta engeli kaldırıldı.");
  });

  document.getElementById("socAccounts").addEventListener("click", async function (e) {
    const btn = e.target.closest("button[data-soc-acc-act]");
    if (!btn) return;
    const row = btn.closest("tr[data-soc-acc]");
    if (!row) return;
    const id = row.dataset.socAcc;
    const acc = (data.accounts || []).find(function (a) { return a.id === id; }) || {};
    const action = btn.dataset.socAccAct;
    if (action === "toggle") {
      ACC_OPEN[id] = !ACC_OPEN[id];
      renderAccounts();
      return;
    }
    if (action === "delete") {
      const reason = window.prompt("“" + (acc.nickname || "") + "” hesabı silinecek. Silme nedenini yaz:");
      if (reason === null) return;
      if (!reason.trim()) { toast("Silme nedeni zorunlu."); return; }
      if (await act({ action: "delete_account", id: id, reason: reason.trim() }, "Hesap silindi.")) delete ACC_OPEN[id];
      return;
    }
    if (action === "block") {
      const email = window.prompt("Engellenecek e-posta:", acc.email || "");
      if (email === null) return;
      const reason = window.prompt("Engelleme nedenini yaz:");
      if (reason === null) return;
      if (!reason.trim()) { toast("Engelleme nedeni zorunlu."); return; }
      await act({ action: "block_email", email: email.trim(), reason: reason.trim() }, "E-posta engellendi.");
    }
  });

  document.getElementById("socSuspicious").addEventListener("click", async function (e) {
    const row = e.target.closest("tr[data-susp-ip]");
    if (!row) return;
    const ip = row.dataset.suspIp;
    if (e.target.closest("[data-susp-ban]")) {
      const reason = window.prompt(ip + " adresi yasaklanacak. Yasak nedenini yaz:", "Şüpheli trafik / saldırı denemesi");
      if (reason === null) return;
      if (!reason.trim()) { toast("Neden zorunlu."); return; }
      await act({ action: "ban_ip", ip: ip, reason: reason.trim() }, "IP ban eklendi: " + ip);
    } else if (e.target.closest("[data-susp-slow]")) {
      const val = window.prompt(ip + " için gecikme (0.1–5 sn):", "1");
      if (val === null) return;
      await act({ action: "slow_ip", ip: ip, seconds: Number(val) }, "Yavaşlatma eklendi: " + ip);
    }
  });

  /* ---------------- Başlangıç ---------------- */
  load();
  setInterval(function () {
    if (document.hidden || !data) return;
    load();
  }, 4000);
})();
