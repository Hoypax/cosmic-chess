/* Hesap sistemi: giriş, kayıt, profil */
(function () {
  "use strict";
  const { sfx, toast } = window.KS;
  const API = "/api/account";

  let account = null;
  let tab = "login";
  let busy = false;
  let overlay = null;
  let autoOpened = false;
  let pendingAfterLogin = null;

  function esc(v) {
    return String(v === null || v === undefined ? "" : v)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function fmtDate(ts, withTime) {
    if (!ts) return "—";
    const d = new Date(ts * 1000);
    const pad = function (n) { return String(n).padStart(2, "0"); };
    const date = pad(d.getDate()) + "." + pad(d.getMonth() + 1) + "." + d.getFullYear();
    if (!withTime) return date;
    return date + " " + pad(d.getHours()) + ":" + pad(d.getMinutes());
  }

  function eventName(ev) {
    return { register: "Kayıt", login: "Giriş", visit: "Ziyaret" }[ev] || ev;
  }

  /* ---------------- Buton ---------------- */
  function getButton() {
    let btn = document.getElementById("accountBtn");
    if (!btn) {
      const actions = document.querySelector(".top-actions");
      if (!actions) return null;
      btn = document.createElement("button");
      btn.className = "ghost-btn account-btn";
      btn.id = "accountBtn";
      btn.type = "button";
      btn.title = "Hesap";
      const sound = document.getElementById("soundBtn");
      if (sound) actions.insertBefore(btn, sound);
      else actions.insertBefore(btn, actions.firstChild);
    }
    if (!btn.dataset.bound) {
      btn.dataset.bound = "1";
      btn.addEventListener("click", function () {
        sfx.click();
        if (account) openProfile();
        else {
          tab = "login";
          openOverlay("auth");
        }
      });
    }
    return btn;
  }

  function updateButton() {
    const btn = getButton();
    if (!btn) return;
    if (account) {
      btn.textContent = (account.role === "soc" ? "🛡 " : "👤 ") + account.nickname;
      btn.classList.add("logged");
      btn.title = account.role === "soc" ? "SoC yetkili hesabı" : "Hesabım: " + account.email;
    } else {
      btn.textContent = "👤 Giriş / Kayıt";
      btn.classList.remove("logged");
      btn.title = "Hesap";
    }
  }

  /* ---------------- Pencere ---------------- */
  function ensureOverlay() {
    if (overlay) return overlay;
    overlay = document.createElement("div");
    overlay.className = "overlay acc-overlay";
    overlay.id = "accOverlay";
    overlay.innerHTML =
      '<div class="dialog acc-dialog" role="dialog" aria-modal="true" aria-labelledby="accTitle">' +
      '<button class="dialog-close" id="accClose" type="button" aria-label="Kapat">✕</button>' +
      '<div class="acc-body" id="accBody"></div>' +
      "</div>";
    document.body.appendChild(overlay);
    overlay.addEventListener("click", function (event) {
      if (event.target === overlay) closeOverlay();
    });
    overlay.addEventListener("click", onOverlayClick);
    overlay.addEventListener("submit", onOverlaySubmit);
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && overlay.classList.contains("open")) closeOverlay();
    });
    return overlay;
  }

  function openOverlay(view) {
    ensureOverlay();
    if (!account) view = "auth";
    if (view === "profile") renderProfile();
    else renderAuth();
    overlay.classList.add("open");
    setTimeout(function () {
      const first = overlay.querySelector("input");
      if (first && view === "auth") first.focus();
    }, 80);
  }

  function closeOverlay() {
    if (!overlay) return;
    overlay.classList.remove("open");
    if (autoOpened && !account) sessionStorage.setItem("ks_acc_skip", "1");
    autoOpened = false;
  }

  /* ---------------- Giriş / Kayıt ---------------- */
  function renderAuth() {
    const body = document.getElementById("accBody");
    const isLogin = tab === "login";
    body.innerHTML =
      '<div class="acc-head"><div class="acc-avatar">' + (isLogin ? "🔑" : "✨") + "</div>" +
      '<h2 id="accTitle">' + (isLogin ? "Tekrar hoş geldin" : "Kozmik hesap oluştur") + "</h2>" +
      '<p class="sub">' + (isLogin ? "Hesabına gir, kaldığın yerden devam et." : "Takma adını seç, e-postanı yaz ve şifreni belirle.") + "</p></div>" +
      '<div class="acc-tabs" role="tablist">' +
      '<button type="button" class="acc-tab' + (isLogin ? " active" : "") + '" data-acc-tab="login" role="tab">Giriş yap</button>' +
      '<button type="button" class="acc-tab' + (!isLogin ? " active" : "") + '" data-acc-tab="register" role="tab">Kayıt ol</button>' +
      "</div>" +
      '<form class="acc-form" id="accForm" autocomplete="on" novalidate>' +
      (isLogin
        ? '<label class="acc-field"><span>E-posta veya takma ad</span><input type="text" id="accLogin" name="login" placeholder="ornek@eposta.com" autocomplete="username" spellcheck="false"></label>' +
          '<label class="acc-field"><span>Şifre</span><input type="password" id="accPass" name="password" placeholder="Şifren" autocomplete="current-password"></label>'
        : '<label class="acc-field"><span>Takma ad</span><input type="text" id="accNick" name="nickname" placeholder="Örn: YıldızSatranççısı" maxlength="24" autocomplete="nickname"></label>' +
          '<label class="acc-field"><span>E-mail</span><input type="email" id="accEmail" name="email" placeholder="ornek@eposta.com" autocomplete="email" spellcheck="false"></label>' +
          '<div class="acc-two">' +
          '<label class="acc-field"><span>Şifre belirle</span><input type="password" id="accPass" name="password" placeholder="En az 6 karakter" autocomplete="new-password"></label>' +
          '<label class="acc-field"><span>Şifre onayı</span><input type="password" id="accPass2" name="password_confirm" placeholder="Şifreyi tekrar yaz" autocomplete="new-password"></label>' +
          "</div>") +
      '<label class="acc-remember"><input type="checkbox" id="accRemember" name="remember" checked><span>Beni hatırla <small>bu cihazda açık kalayım</small></span></label>' +
      '<p class="pass-error" id="accError"></p>' +
      '<div class="dialog-actions acc-actions">' +
      '<button class="btn secondary" id="accSkip" type="button">Misafir olarak devam et</button>' +
      '<button class="btn" id="accSubmit" type="submit">' + (isLogin ? "Giriş yap →" : "Hesap oluştur →") + "</button>" +
      "</div></form>" +
      '<p class="acc-note">' + (isLogin
        ? "Hesabın yok mu? Üstteki <b>Kayıt ol</b> sekmesine geç."
        : "Buradan herkes normal hesap açar. Yetkili (SoC) hesabı ayrı bir türdür ve bu formdan açılamaz.") + "</p>";
  }

  /* ---------------- Profil ---------------- */
  function listChips(items, emptyText) {
    if (!items || !items.length) return '<span class="acc-none">' + emptyText + "</span>";
    return items.map(function (v) { return '<span class="acc-chip">' + esc(v) + "</span>"; }).join("");
  }

  function renderProfile() {
    const body = document.getElementById("accBody");
    if (!body) return;
    if (!account) { renderAuth(); return; }
    const a = account;
    const hist = (a.history || []).slice().reverse().slice(0, 8);
    const initial = (a.nickname || "?").trim().charAt(0).toUpperCase();
    body.innerHTML =
      '<div class="acc-head acc-profile-head"><div class="acc-avatar acc-initial">' + esc(initial) + "</div>" +
      '<h2 id="accTitle">' + esc(a.nickname) + (a.role === "soc" ? ' <small style="font-size:12px;color:#ffd479">yetkili</small>' : "") + "</h2>" +
      '<p class="sub">' + esc(a.email) + (a.locked ? ' · <b class="acc-locked">Yönetici tarafından kilitli</b>' : "") + "</p></div>" +
      '<div class="acc-stats">' +
      '<div><span>Üyelik</span><b>' + fmtDate(a.created) + "</b></div>" +
      '<div><span>Giriş sayısı</span><b>' + (a.logins || 0) + "</b></div>" +
      '<div><span>Başlatılan oyun</span><b>' + (a.games || 0) + "</b></div>" +
      '<div><span>Son görülme</span><b>' + fmtDate(a.last_seen, true) + "</b></div>" +
      "</div>" +
      '<div class="acc-section"><h4>🌐 Kullandığın İP adresleri</h4><div class="acc-chips">' + listChips(a.ips, "Henüz kayıt yok.") + "</div></div>" +
      '<div class="acc-section"><h4>💻 Kullandığın işletim sistemleri</h4><div class="acc-chips">' + listChips(a.os, "Henüz kayıt yok.") + "</div></div>" +
      '<div class="acc-section"><h4>🧭 Kullandığın tarayıcılar</h4><div class="acc-chips">' + listChips(a.browsers, "Henüz kayıt yok.") + "</div></div>" +
      (hist.length
        ? '<div class="acc-section"><h4>🕘 Son hareketler</h4><div class="acc-table-wrap"><table class="acc-table"><thead><tr><th>Zaman</th><th>Olay</th><th>İP</th><th>Sistem</th><th>Tarayıcı</th></tr></thead><tbody>' +
          hist.map(function (h) {
            return "<tr><td>" + fmtDate(h.time, true) + "</td><td>" + esc(eventName(h.event)) + "</td><td>" + esc(h.ip) + "</td><td>" + esc(h.os) + "</td><td>" + esc(h.browser) + "</td></tr>";
          }).join("") + "</tbody></table></div></div>"
        : "") +
      '<div class="dialog-actions acc-actions">' +
      (a.role === "soc" ? '<a class="btn" href="/soc">🛡 SoC Paneli</a>' : "") +
      '<button class="btn secondary" id="accLogout" type="button">Çıkış yap</button>' +
      '<button class="btn" id="accCloseBtn" type="button">Kapat</button>' +
      "</div>";
  }

  async function openProfile() {
    await refresh(false);
    openOverlay("profile");
  }

  /* ---------------- Mod kapısı ---------------- */
  function requireLogin(callback) {
    if (account) {
      if (typeof callback === "function") callback();
      return true;
    }
    pendingAfterLogin = typeof callback === "function" ? callback : null;
    tab = "login";
    openOverlay("auth");
    toast("Bu mod için hesap oluşturmalısın veya giriş yapmalısın.");
    return false;
  }

  /* ---------------- Olaylar ---------------- */
  function onOverlayClick(event) {
    const el = event.target;
    if (el.closest("#accClose") || el.closest("#accCloseBtn") || el.closest("#accSkip")) {
      closeOverlay();
      return;
    }
    const tabBtn = el.closest("[data-acc-tab]");
    if (tabBtn) {
      tab = tabBtn.dataset.accTab;
      renderAuth();
      sfx.click();
      return;
    }
    if (el.closest("#accLogout")) logout();
  }

  function onOverlaySubmit(event) {
    if (!event.target.closest("#accForm")) return;
    event.preventDefault();
    submitAuth();
  }

  async function submitAuth() {
    if (busy) return;
    const errEl = document.getElementById("accError");
    const val = function (id) {
      const el = document.getElementById(id);
      return el ? el.value : "";
    };
    const remember = !!(document.getElementById("accRemember") && document.getElementById("accRemember").checked);
    const password = val("accPass");
    let payload;
    if (tab === "login") {
      const login = val("accLogin").trim();
      if (!login || !password) { errEl.textContent = "Takma ad / e-posta ve şifre gerekli."; return; }
      payload = { login: login, password: password, remember: remember };
    } else {
      const nickname = val("accNick").trim();
      const email = val("accEmail").trim();
      const confirm = val("accPass2");
      if (nickname.length < 2 || nickname.length > 24) { errEl.textContent = "Takma ad 2–24 karakter olmalı."; return; }
      if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) { errEl.textContent = "Geçerli bir e-mail yaz."; return; }
      if (password.length < 6) { errEl.textContent = "Şifre en az 6 karakter olmalı."; return; }
      if (password !== confirm) { errEl.textContent = "Şifreler aynı değil."; return; }
      payload = { nickname: nickname, email: email, password: password, password_confirm: confirm, remember: remember };
    }
    busy = true;
    const btn = document.getElementById("accSubmit");
    if (btn) { btn.disabled = true; btn.dataset.label = btn.textContent; btn.textContent = "Bekle..."; }
    let res = null;
    try {
      const r = await fetch(API + (tab === "login" ? "/login" : "/register"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify(payload),
      });
      res = await r.json();
    } catch (e) {
      res = { ok: false, error: "Bağlantı koptu. Tekrar dene." };
    }
    busy = false;
    if (btn) { btn.disabled = false; btn.textContent = btn.dataset.label || btn.textContent; }
    if (!res || !res.ok) {
      if (errEl) errEl.textContent = (res && res.error) || "İşlem olmadı.";
      sfx.lose();
      return;
    }
    account = res.account;
    sessionStorage.removeItem("ks_acc_skip");
    updateButton();
    autoOpened = false;
    closeOverlay();
    sfx.win();
    toast((tab === "login" ? "Hoş geldin, " : "Hesabın hazır, ") + account.nickname + "!");
    const next = pendingAfterLogin;
    pendingAfterLogin = null;
    if (typeof next === "function") setTimeout(next, 80);
  }

  async function logout() {
    try {
      await fetch(API + "/logout", { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin", body: "{}" });
    } catch (e) { /* yoksay */ }
    account = null;
    pendingAfterLogin = null;
    sessionStorage.removeItem("ks_acc_skip");
    updateButton();
    sfx.click();
    toast("Çıkış yapıldı.");
    closeOverlay();
    tab = "login";
  }

  async function refresh(visit) {
    try {
      const r = await fetch(API + "/me" + (visit ? "?visit=1" : ""), { credentials: "same-origin" });
      const d = await r.json();
      account = d && d.ok ? d.account : null;
    } catch (e) {
      account = null;
    }
    updateButton();
    return account;
  }

  /* ---------------- Başlangıç ---------------- */
  updateButton();
  const readyPromise = refresh(true).then(function (acc) {
    const isMain = location.pathname === "/" || location.pathname === "";
    if (!acc && isMain && !sessionStorage.getItem("ks_acc_skip")) {
      autoOpened = true;
      setTimeout(function () { if (!account) openOverlay("auth"); }, 420);
    }
    return acc;
  });

  window.KSAccount = {
    account: function () { return account; },
    ready: function () { return readyPromise; },
    requireLogin: requireLogin,
    openAuth: function (which) {
      tab = which === "register" ? "register" : "login";
      openOverlay("auth");
    },
  };
})();
 