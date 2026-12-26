/* Menü: mod seçimi, renk ve seviye kurulumu */
(function () {
  "use strict";
  const { sfx, toast } = window.KS;

  const overlay = document.getElementById("setupOverlay");
  const title = document.getElementById("setupTitle");
  const sub = document.getElementById("setupSub");
  const body = document.getElementById("setupBody");
  const startBtn = document.getElementById("setupStart");
  const soundBtn = document.getElementById("soundBtn");
  const announce = document.getElementById("announce");

  const LEVELS = [
    { elo: 250, name: "Uzay Tozu", avatar: "🐣", tag: "İlk adımlar. Ron konuşur, sen öğrenirsin." },
    { elo: 500, name: "Küçük Ay", avatar: "🌙", tag: "Taşları tanıyorsun. Şimdi plan zamanı." },
    { elo: 750, name: "Kuyruklu Yıldız", avatar: "☄️", tag: "Hızlı ama düzensiz bir rakip." },
    { elo: 1000, name: "Nebula Şövalyesi", avatar: "⚔️", tag: "Son sınav. Buradan sonrası pratik." },
  ];
  const BOTS = [
    { id: "insan", name: "Normal İnsan", elo: "200", avatar: "🧑‍🚀", tag: "Satrancı yeni öğrenen biri" },
    { id: "orta", name: "Orta Düzey", elo: "800", avatar: "🎩", tag: "Kulüp masasında oturur" },
    { id: "isini", name: "İşini Biliyor", elo: "1300", avatar: "🧐", tag: "Not defteri hep yanında" },
    { id: "infortus", name: "İNFORTUS Aİ+", elo: "1800", avatar: "🤖", tag: "Duygu modülü kapalı" },
    { id: "bill", name: "Bill Cipher", elo: "???", avatar: "👁️", tag: "ELO'su 2000–2500 arası, gizli" },
  ];
  const LOCK_TEXT = {
    learn: "Satranç Öğren",
    bot: "Robotlara Karşı Oyna",
    card: "Kartlı Satranç",
    classic: "Klasik Satranç",
    mega: "MEGA Satranç",
    enhanced: "Güçlendirilmiş Satranç",
  };

  let mode = null;
  let level = 250;
  let color = "white";
  let bot = "insan";
  let eloOne = false;
  let lockedModes = [];
  let maintenance = false;

  soundBtn.addEventListener("click", function () {
    const muted = sfx.toggle();
    soundBtn.textContent = muted ? "🔇 Ses kapalı" : "🔊 Ses";
    if (!muted) sfx.click();
  });
  if (sfx.isMuted()) soundBtn.textContent = "🔇 Ses kapalı";

  function choice(label, value, selected, hint, extraClass) {
    return '<button type="button" class="choice ' + (selected ? "active" : "") +
      (extraClass ? " " + extraClass : "") + '" data-value="' + value + '">' +
      label + (hint ? "<small>" + hint + "</small>" : "") + "</button>";
  }

  function colorSection() {
    return '<div class="setup-section"><h4>Rengini seç</h4><div class="choice-row" data-group="color">' +
      choice("<b>♔ Beyaz</b>", "white", color === "white", "İlk hamle sende") +
      choice("<b>♚ Siyah</b>", "black", color === "black", "Rakip başlar") +
      choice("<b>🎲 Rastgele</b>", "random", color === "random", "Kader karar versin") +
      "</div></div>";
  }

  function openSetup(which) {
    if (lockedModes.indexOf(which) >= 0) {
      toast((LOCK_TEXT[which] || "Bu mod") + " şu an yönetici tarafından kapatıldı.");
      return;
    }
    if (maintenance) {
      toast("Sunucu bakımda. Birazdan döneriz.");
      return;
    }
    mode = which;
    overlay.classList.add("open");
    startBtn.textContent = "Başla →";
    if (which === "learn") {
      title.textContent = "Satranç Öğren";
      sub.textContent = "Büyükusta Ron yanında olacak. Seviyeni seç, renk senin.";
      body.innerHTML =
        '<div class="setup-section"><h4>Seviye</h4><div class="choice-row" data-group="level">' +
        LEVELS.map(function (l) {
          return '<button type="button" class="choice ' + (level === l.elo ? "active" : "") +
            '" data-value="' + l.elo + '"><b>' + l.avatar + " " + (eloOne ? "1" : l.elo) + "</b><small>" + l.name + "</small></button>";
        }).join("") +
        "</div>" +
        '<div class="note" id="levelNote">' + (LEVELS.find(function (l) { return l.elo === level; }) || LEVELS[0]).tag + "</div></div>" +
        colorSection() +
        '<div class="note">1000 ELO’yu da devirirsen Ron sana şunu söyleyecek: ' +
        '“Artık pratikler ve deneyimle gelişebilirsin.” Ron her hamline 10 üzerinden puan verir, ' +
        "tehdit altındaki taşları ve iyi hamleyi gösterir.</div>";
    } else if (which === "bot") {
      title.textContent = "Robotlara Karşı Oyna";
      sub.textContent = "Beş rakip var. Yardım yok, sadece sen ve tahta.";
      body.innerHTML =
        '<div class="setup-section"><h4>Rakip</h4><div class="bot-choice" data-group="bot">' +
        BOTS.map(function (b) {
          return '<button type="button" class="choice ' + (bot === b.id ? "active" : "") +
            '" data-value="' + b.id + '"><b>' + b.avatar + " " + b.name + "</b><small>ELO " + b.elo + "</small><small>" +
            b.tag + "</small></button>";
        }).join("") +
        "</div>" +
        '<div class="note" id="botNote">' + (BOTS.find(function (b) { return b.id === bot; }) || BOTS[0]).tag + "</div></div>" +
        colorSection() +
        '<div class="note">Bill Cipher’ın ELO’su maç başında gizlidir. Maç sonunda öğrenirsin. ' +
        "Bill kaybederse tahtayı moleküllerine ayırır ve rövanş ister. Kazanırsa şahını taşa çevirip cebine atar. " +
        "Şah çekince ve köşeye sıkışınca el sıkışmak ister. Dikkatli ol.</div>";
    }
  }

  function closeSetup() {
    overlay.classList.remove("open");
  }

  function enterMode(which) {
    if (which === "card" || which === "classic" || which === "mega" || which === "enhanced") {
      if (lockedModes.indexOf(which) >= 0) {
        toast((LOCK_TEXT[which] || "Bu mod") + " şu an yönetici tarafından kapatıldı.");
        return;
      }
      if (maintenance) {
        toast("Sunucu bakımda. Birazdan döneriz.");
        return;
      }
      window.location.href = "/oyun?mode=" + which;
      return;
    }
    openSetup(which);
  }

  document.querySelectorAll(".mode-card").forEach(function (card) {
    card.addEventListener("click", function () {
      sfx.click();
      const which = card.dataset.mode;
      if (which !== "classic" && window.KSAccount) {
        window.KSAccount.requireLogin(function () { enterMode(which); });
        return;
      }
      enterMode(which);
    });
  });

  body.addEventListener("click", function (event) {
    const target = event.target.closest(".choice");
    if (!target || !target.dataset.value) return;
    const group = target.parentElement.dataset.group;
    Array.from(target.parentElement.children).forEach(function (node) {
      node.classList.remove("active");
    });
    target.classList.add("active");
    sfx.click();
    if (group === "level") {
      level = Number(target.dataset.value);
      const found = LEVELS.find(function (l) { return l.elo === level; });
      const note = document.getElementById("levelNote");
      if (note && found) note.textContent = found.tag;
    } else if (group === "bot") {
      bot = target.dataset.value;
      const found = BOTS.find(function (b) { return b.id === bot; });
      const note = document.getElementById("botNote");
      if (note && found) note.textContent = found.tag;
    } else if (group === "color") {
      color = target.dataset.value;
    }
  });

  startBtn.addEventListener("click", function () {
    if (!mode) return;
    sfx.click();
    const go = function () {
      const params = new URLSearchParams({ mode: mode, color: color });
      if (mode === "learn") params.set("level", String(level));
      if (mode === "bot") params.set("bot", bot);
      window.location.href = "/oyun?" + params.toString();
    };
    if (mode !== "classic" && window.KSAccount) {
      window.KSAccount.requireLogin(go);
      return;
    }
    go();
  });

  document.getElementById("setupClose").addEventListener("click", closeSetup);
  document.getElementById("setupCancel").addEventListener("click", closeSetup);
  overlay.addEventListener("click", function (event) {
    if (event.target === overlay) closeSetup();
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") closeSetup();
  });

  // Sunucudan güncel ELO'lar, duyuru ve kilitli modlar
  fetch("/api/levels").then(function (r) { return r.json(); }).then(function (data) {
    if (!data || !data.ok) return;
    eloOne = !!data.elo_one;
    maintenance = !!data.maintenance;
    lockedModes = data.locked_modes || [];
    (data.bots || []).forEach(function (remote) {
      const local = BOTS.find(function (b) { return b.id === remote.id; });
      if (local) {
        local.name = remote.name || local.name;
        local.elo = remote.elo === null || remote.elo === undefined ? "???" : String(remote.elo);
        local.tag = remote.tag || local.tag;
        local.avatar = remote.avatar || local.avatar;
      }
    });
    (data.learn || []).forEach(function (remote) {
      const local = LEVELS.find(function (l) { return l.elo === remote.elo; });
      if (local) {
        local.name = remote.name || local.name;
        local.tag = remote.tag || local.tag;
        local.avatar = remote.avatar || local.avatar;
      }
    });
    lockedModes.forEach(function (m) {
      const card = document.querySelector('.mode-card[data-mode="' + m + '"]');
      if (card) card.classList.add("locked-mode");
    });
    if (announce) {
      if (data.announcement) {
        announce.hidden = false;
        announce.innerHTML = '<span class="announce-tag">📡 Duyuru</span><span>' + data.announcement + "</span>";
      }
      if (data.maintenance) {
        announce.hidden = false;
        announce.innerHTML = '<span class="announce-tag">🛠 Bakım</span><span>Sunucu şu an bakımda. Yeni oyun başlatılamaz.</span>';
        announce.classList.add("maintenance");
      }
    }
  }).catch(function () { /* sessizce geç */ });

  // Rastgele bir ipucu balonu
  const tips = [
    "İpucu: Merkezi kontrol eden, tahtayı kontrol eder.",
    "İpucu: Şahını erken oyuna sokma. O bir kral, kurye değil.",
    "İpucu: Her hamleden önce rakibin tehditlerine bak.",
    "İpucu: Piyonlar geri gitmez. Kararlarını ona göre ver.",
    "İpucu: Beraberlik de bir sonuçtur, ama zafer daha güzel.",
  ];
  setTimeout(function () { toast(tips[Math.floor(Math.random() * tips.length)]); }, 1400);
})();