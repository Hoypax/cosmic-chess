/* Oyun tahtası: tıklama, panel, animasyonlar */
(function () {
  "use strict";
  const { sfx, postJSON, toast, typeText, el } = window.KS;

  const params = new URLSearchParams(location.search);
  const mode = params.get("mode") || "classic";

  const boardEl = document.getElementById("board");
  const boardShell = document.getElementById("boardShell");
  const statusText = document.getElementById("statusText");
  const statusDot = document.getElementById("statusDot");
  const statusSide = document.getElementById("statusSide");
  const topPlayer = document.getElementById("topPlayer");
  const bottomPlayer = document.getElementById("bottomPlayer");
  const sidePanel = document.getElementById("sidePanel");
  const movesList = document.getElementById("movesList");
  const moveCount = document.getElementById("moveCount");
  const modal = document.getElementById("modal");
  const dialog = document.getElementById("dialog");
  const undoBtn = document.getElementById("undoBtn");
  const flipBtn = document.getElementById("flipBtn");
  const resignBtn = document.getElementById("resignBtn");
  const newBtn = document.getElementById("newBtn");
  const soundBtn = document.getElementById("soundBtn");
  const enhFeed = document.getElementById("enhFeed");

  const MODE_TITLES = {
    learn: "Satranç Öğren",
    bot: "Robotlara Karşı",
    card: "Kartlı Satranç",
    classic: "Klasik Satranç",
    mega: "MEGA Satranç",
    enhanced: "Güçlendirilmiş Satranç",
  };
  const GLYPH = { p: "♟", n: "♞", b: "♝", r: "♜", q: "♛", k: "♚", g: "♟" };
  const NAME = { p: "Piyon", n: "At", b: "Fil", r: "Kale", q: "Vezir", k: "Şah", g: "Koruma" };
  const RUS = { r: "Kale", p: "Piyon", b: "Fil", n: "At" };
  const FILES8 = ["a", "b", "c", "d", "e", "f", "g", "h"];
  const FILES16 = "abcdefghijklmnop".split("");
  const CARD_INFO = {
    0: { name: "Boşluk", joke: "Uzay boşluğu. Sıra rakibe geçer." },
    1: { name: "Tek Hamle", joke: "Bir adım. Sağlam ama mütevazı." },
    2: { name: "İkiz Hamle", joke: "İki hamle art arda. Rakip izler." },
    3: { name: "Üçlü Hamle", joke: "Üç hamle! Kader sana gülümsedi." },
  };
  const RON_GREETINGS = [
    "Merhaba çaylak. Ben Ron. Tahtaya bak, taşlara bak, bana bak. Hazırsan başla.",
    "Hoş geldin. Ben Büyükusta Ron. Merak etme, her hamleni puanlayacağım. Nazikçe.",
    "Yeni bir öğrenci. Güzel. Unutma: satranç sabırdır, ben ise sabırsızım. Başlayalım.",
  ];

  let state = null;
  let selected = null;
  let busy = false;
  let orientation = "white";
  let resultShownFor = null;
  let shownOfferKey = null;
  let lastEventId = 0;
  let pollTimer = null;
  let thinkStart = 0;
  let rematchPending = false;
  let lastBoardSig = "";
  let prevPieces = {};
  let pendingAction = null;
  let animatingFx = false;
  let hiddenFxSquare = null;
  let inactiveWarnEl = document.getElementById("inactiveWarn");
  let inactiveTimer = null;
  let inactiveKey = "";
  let inactiveWarnAt = 0;
  let inactiveDeadline = 0;
  let inactiveWarned = false;
  let inactiveClosing = false;

  document.title = "Kozmik Satranç — " + (MODE_TITLES[mode] || "Oyun");
  document.getElementById("modeTitle").textContent = MODE_TITLES[mode] || "Kozmik Satranç";

  /* ---------------- Kurulum ---------------- */
  async function start() {
    if (window.KSAccount && window.KSAccount.ready) {
      const acc = await window.KSAccount.ready();
      if (mode !== "classic" && !acc) {
        toast("Bu mod için hesap oluşturmalısın veya giriş yapmalısın.");
        setTimeout(function () { location.href = "/"; }, 900);
        return;
      }
    }
    const body = { mode: mode, color: params.get("color") || "white" };
    if (mode === "learn") body.level = Number(params.get("level")) || 250;
    if (mode === "bot") body.bot = params.get("bot") || "insan";
    const res = await postJSON("/api/game/new", body);
    if (!res.ok) {
      toast(res.error || "Oyun kurulamadı.");
      return;
    }
    adoptState(res.state, true);
  }

  function adoptState(next, fresh) {
    state = next;
    orientation = state.orientation || "white";
    if (fresh) {
      selected = null;
      resultShownFor = null;
      shownOfferKey = null;
      lastEventId = maxEventId(state);
      rematchPending = false;
      thinkStart = state.bot_thinking ? Date.now() : 0;
      lastBoardSig = "";
      prevPieces = {};
      pendingAction = null;
      lastFeedKey = "";
      lastGrantKey = "";
      boardEl.classList.remove("golden-w", "golden-b");
    }
    if (state.opponent && state.opponent.name) {
      document.title = state.opponent.name + " — Kozmik Satranç";
    }
    render();
    if (state.bot_thinking) startPolling();
    else stopPolling();
  }

  function maxEventId(st) {
    const events = (st && st.bill && st.bill.events) || [];
    return events.reduce(function (m, e) { return Math.max(m, e.id || 0); }, 0);
  }

  /* ---------------- Bot bekleme (yoklama) ---------------- */
  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function startPolling() {
    stopPolling();
    if (!thinkStart) thinkStart = Date.now();
    pollTimer = setInterval(async function () {
      if (!state || !state.bot_thinking) {
        stopPolling();
        return;
      }
      let res = null;
      try {
        const r = await fetch("/api/game/state?game_id=" + encodeURIComponent(state.id));
        res = await r.json();
      } catch (err) {
        res = null;
      }
      if (!res || !res.ok) return;
      const before = state;
      const moved = (before.history || []).length !== (res.state.history || []).length ||
        JSON.stringify(before.last_move) !== JSON.stringify(res.state.last_move) ||
        before.result !== res.state.result;
      const changed = JSON.stringify(before) !== JSON.stringify(res.state);
      state = res.state;
      if (!state.bot_thinking) {
        thinkStart = 0;
        stopPolling();
        if (moved) {
          sfx.move();
          if (state.check) sfx.check();
        }
      }
      if (changed) render();
      else renderStatus();
    }, 420);
  }

  /* ---------------- Tahta ---------------- */
  function boardSignature() {
    if (!state) return "";
    const sq = {};
    Object.keys(state.squares).forEach(function (k) { sq[k] = state.squares[k].t + state.squares[k].c; });
    const enh = state.enhanced;
    return JSON.stringify({
      s: sq,
      c: state.check,
      l: state.last_move,
      sel: selected,
      o: orientation,
      z: state.size,
      ch: state.bill && state.bill.lightning_square,
      e: enh ? {
        sh: enh.shield, ra: enh.rage_armed, re: enh.rage_extra, g: enh.guards,
        ms: enh.mercenary_squares, gw: enh.guard_window, gl: enh.guard_left, d: enh.deus,
        w: enh.walls, fz: enh.freezes, cl: enh.clones, mu: enh.must_use,
      } : null,
      pa: pendingAction ? { t: pendingAction.type, f: pendingAction.from || null, p: pendingAction.picks || [] } : null,
    });
  }

  function renderBoard(force) {
    if (!state) return;
    const sig = boardSignature();
    if (!force && sig === lastBoardSig) return;
    lastBoardSig = sig;
    const size = state.size || 8;
    const files = size === 16 ? (orientation === "white" ? FILES16 : FILES16.slice().reverse()) : (orientation === "white" ? FILES8 : FILES8.slice().reverse());
    const ranks = [];
    for (let r = size; r >= 1; r--) ranks.push(r);
    if (orientation === "black") ranks.reverse();
    const last = state.last_move || [];
    const legalTargets = selected && state.legal[selected] ? state.legal[selected] : [];
    const charged = state.bill && state.bill.lightning_square;
    const enh = state.enhanced || null;
    const turnKey = enh ? enh.turn : null;
    const enragedSq = enh && turnKey && enh.rage_extra ? enh.rage_extra[turnKey] : null;
    const wallInfo = {};
    ((enh && enh.walls) || []).forEach(function (w) { (w.squares || []).forEach(function (s) { wallInfo[s] = w.left; }); });
    const frostInfo = {};
    if (enh && enh.freezes) {
      ["w", "b"].forEach(function (c) {
        Object.keys(enh.freezes[c] || {}).forEach(function (s) { frostInfo[s] = enh.freezes[c][s]; });
      });
    }
    const picks = pendingAction && pendingAction.picks ? pendingAction.picks : [];
    const pickFrom = pendingAction && pendingAction.from ? pendingAction.from : null;

    boardEl.innerHTML = "";
    boardEl.style.opacity = "1";
    boardEl.classList.toggle("mega", size === 16);
    boardEl.classList.toggle("enhanced", mode === "enhanced");
    boardEl.style.gridTemplateColumns = "repeat(" + size + ", 1fr)";
    boardEl.style.gridTemplateRows = "repeat(" + size + ", 1fr)";
    const nextPieces = {};

    for (let r = 0; r < size; r++) {
      for (let f = 0; f < size; f++) {
        const file = files[f];
        const rank = ranks[r];
        const sq = file + rank;
        const piece = state.squares[sq];
        const hideFx = !!animatingFx && hiddenFxSquare === sq;
        const light = (file.charCodeAt(0) - 96 + rank) % 2 === 1;
        const cell = el("div", "sq " + (light ? "light" : "dark"));
        cell.dataset.sq = sq;
        cell.setAttribute("role", "gridcell");
        cell.setAttribute("aria-label", sq + (piece ? " " + (piece.c === "w" ? "beyaz " : "siyah ") + NAME[piece.t] : ""));
        if (last.includes(sq)) cell.classList.add("last");
        if (state.check === sq) cell.classList.add("check");
        if (charged === sq) cell.classList.add("charged");
        if (selected === sq) cell.classList.add("selected");
        if (enragedSq === sq) cell.classList.add("enraged");
        if (!hideFx && enh && enh.mercenary_squares && enh.mercenary_squares[sq]) cell.classList.add("mercenary");
        if (!hideFx && enh && piece && piece.t === "k" && enh.shield && enh.shield[piece.c]) cell.classList.add("shielded");
        if (!hideFx && piece && piece.t === "g") cell.classList.add("guard-sq", "guard-" + piece.c);
        if (wallInfo[sq] !== undefined) {
          cell.classList.add("wall-sq");
          if (!hideFx) cell.appendChild(el("span", "wall-block", "🧱"));
        }
        if (frostInfo[sq]) {
          cell.classList.add("frozen-sq");
          cell.appendChild(el("span", "frost-badge", "❄️"));
          if (frostInfo[sq] > 1) cell.appendChild(el("span", "frost-count", String(frostInfo[sq])));
        }
        if (piece && piece.clone) cell.classList.add("clone-sq");
        if (picks.indexOf(sq) >= 0) cell.classList.add("enh-pick");
        if (pickFrom === sq) cell.classList.add("enh-pick-from");
        if (!hideFx && legalTargets.includes(sq)) {
          const dot = el("span", "dot" + (piece ? " capture" : ""));
          cell.appendChild(dot);
        }
        if (piece && !hideFx) {
          const node = el("span", "piece " + piece.c + (piece.t === "g" ? " guard" : "") + (piece.clone ? " clone-piece" : ""), GLYPH[piece.t] || "");
          const key = piece.t + piece.c + (piece.clone ? "*" : "");
          nextPieces[sq] = key;
          if (prevPieces[sq] !== key) node.classList.add("enter");
          cell.appendChild(node);
          if (piece.clone) cell.appendChild(el("span", "mirror-badge", "🪞"));
        }
        const mercHere = !hideFx && !!(enh && piece && piece.t !== "g" && enh.mercenary_squares && enh.mercenary_squares[sq] === piece.c);
        if (mercHere) cell.appendChild(el("span", "coin-fx", "🪙"));
        if (r === size - 1) cell.appendChild(el("span", "coord file", file));
        if (f === 0) cell.appendChild(el("span", "coord rank", String(rank)));
        boardEl.appendChild(cell);
      }
    }
    prevPieces = nextPieces;
  }

  /* ---------------- Oyuncu kartları ---------------- */
  function renderPlayers() {
    if (!state) return;
    const human = state.human_color;
    const opp = state.opponent;
    const turn = state.turn;
    const twoPlayer = mode !== "learn" && mode !== "bot";
    const topColor = twoPlayer ? "black" : (human === "white" ? "black" : "white");
    const bottomColor = twoPlayer ? "white" : human;

    if (opp) {
      const elo = opp.is_bill ? (state.bill.revealed ? state.bill.revealed : "???") : opp.elo;
      const mystery = opp.is_bill && !state.bill.revealed;
      topPlayer.innerHTML =
        '<div class="player-avatar">' + (opp.avatar || "🤖") + "</div>" +
        '<div class="player-meta"><b>' + (opp.name || "Rakip") + "</b><span>" + (opp.tag || "") + "</span></div>" +
        '<div class="elo-tag ' + (mystery ? "mystery" : "") + '">ELO ' + elo + "</div>" +
        '<div class="captured">' + (state.captured[topColor] || []).join("") + "</div>";
    } else {
      topPlayer.innerHTML =
        '<div class="player-avatar">♚</div>' +
        '<div class="player-meta"><b>Siyah</b><span>2. oyuncu' + (mode === "mega" ? " · MEGA" : "") + "</span></div>" +
        '<div class="captured">' + (state.captured.black || []).join("") + "</div>";
    }

    const bottomName = opp ? "Sen" : "Beyaz";
    const bottomSub = opp ? ("Sen · " + (bottomColor === "white" ? "beyaz taşlar" : "siyah taşlar")) : "1. oyuncu" + (mode === "mega" ? " · MEGA" : "");
    bottomPlayer.innerHTML =
      '<div class="player-avatar">' + (bottomColor === "white" ? "♔" : "♚") + "</div>" +
      '<div class="player-meta"><b>' + bottomName + "</b><span>" + bottomSub + "</span></div>" +
      '<div class="captured">' + (state.captured[bottomColor] || []).join("") + "</div>";

    topPlayer.classList.toggle("active", turn === topColor && !state.result);
    bottomPlayer.classList.toggle("active", turn === bottomColor && !state.result);
  }

  /* ---------------- Durum ---------------- */
  function renderStatus() {
    if (!state) return;
    const waiting = busy || state.bot_thinking;
    let text = state.status;
    if (waiting) {
      const secs = thinkStart ? Math.max(0, Math.floor((Date.now() - thinkStart) / 1000)) : 0;
      text = "Rakip düşünüyor… (" + secs + " sn)";
    }
    statusText.textContent = text;
    statusDot.className = "status-dot" + (state.result ? " over" : waiting || state.status.indexOf("düşünüyor") >= 0 ? " waiting" : "");
    let side = "";
    if (state.result) side = "Oyun bitti";
    else if (mode === "card") side = "Kartlı mod";
    else if (mode === "classic" || mode === "mega" || mode === "enhanced") side = "Sıra: " + (state.turn === "white" ? "Beyaz" : "Siyah");
    else if (state.human_color) side = "Sen: " + (state.human_color === "white" ? "Beyaz" : "Siyah");
    if (state.bill && state.bill.lightning_square) side += " · ⚡ şarj aktif";
    statusSide.textContent = side;
  }

  /* ---------------- Yan panel ---------------- */
  function renderSide() {
    if (!state) return;
    if (mode === "learn") renderCoach();
    else if (mode === "bot") renderBot();
    else if (mode === "card") renderCardPanel();
    else if (mode === "enhanced") renderEnhancedPanel();
    else renderClassicPanel();
  }

  function renderCoach() {
    const c = state.coach || {};
    const points = typeof c.points === "number" ? c.points : null;
    const ringColor = points === null ? "rgba(100,160,230,.4)" : points >= 8 ? "#63e6ff" : points >= 5 ? "#ffd479" : "#ff6b81";
    const grade = points === null ? "İlk hamleni bekliyorum"
      : points === 10 ? "Kusursuz" : points >= 8 ? "Çok iyi" : points >= 6 ? "Fena değil"
      : points >= 4 ? "İdare eder" : points >= 2 ? "Riskli" : "Felaket";
    const speech = c.comment || RON_GREETINGS[Math.floor(Math.random() * RON_GREETINGS.length)];
    const ringBg = "conic-gradient(" + ringColor + " " + (points === null ? 0 : points * 10) + "%, rgba(90,140,210,.16) 0)";

    const threats = (c.attacked || []).length
      ? c.attacked.slice(0, 4).map(function (t) {
          return '<span class="threat"><span class="sym">' + t.symbol + "</span> " + t.sq + " " + t.name +
            (t.hanging ? " <em>korunmasız</em>" : " <em>saldırıda</em>") + "</span>";
        }).join("")
      : '<span class="none">Şu an tehdit yok. Ron rahat.</span>';
    const opps = (c.opportunities || []).length
      ? c.opportunities.slice(0, 3).map(function (t) {
          return '<span class="threat safe"><span class="sym">' + t.symbol + "</span> " + t.sq +
            " " + t.name + " <em>vurulabilir</em></span>";
        }).join("")
      : '<span class="none">Bedava taş görünmüyor. Sabır.</span>';

    sidePanel.innerHTML =
      '<div class="panel">' +
      '<div class="panel-head"><div class="avatar">🧙</div><div><b>Büyükusta Ron</b>' +
      "<span>kişisel antrenörün · seviye " + (state.level || 250) + "</span></div></div>" +
      '<div class="score-row">' +
      '<div class="score-ring" id="scoreRing" style="background:' + ringBg + '"><span>' + (points === null ? "–" : points) + "<small>PUAN</small></span></div>" +
      '<div class="grade"><span class="grade">Son hamlen</span><b>' + grade + "</b>" +
      "<em>" + (points === null ? "10 üzerinden değerlendireceğim" : points + " / 10") + "</em></div></div>" +
      "<h4>Ron diyor ki</h4>" +
      '<div class="speech" id="ronSpeech"></div>' +
      (c.in_check ? '<div class="hint-line" style="border-color:rgba(255,107,129,.45);color:#ffb9c6">⚠ Şahın tehdit altında. Önce şahı güvene al.</div>' : "") +
      (c.best_san
        ? '<div class="hint-line">♟ Öneri <b>' + c.best_san + "</b>" +
          (typeof c.eval === "number" ? '<span class="eval">değerlendirme ' + (c.eval > 0 ? "+" : "") + c.eval + "</span>" : "") + "</div>"
        : "") +
      (c.best_from ? '<button class="btn small secondary" id="showHint" type="button">Ron’un hamlesini göster</button>' : "") +
      "<h4>Tehdit altında</h4><div class=\"tag-list\">" + threats + "</div>" +
      "<h4>Fırsatlar</h4><div class=\"tag-list\">" + opps + "</div>" +
      "</div>";

    const speechEl = document.getElementById("ronSpeech");
    if (speechEl && speechEl.dataset.text !== speech) {
      speechEl.dataset.text = speech;
      typeText(speechEl, speech, 14);
    }
  }

  function renderBot() {
    const opp = state.opponent || {};
    const bill = state.bill;
    const quote = opp.quote || opp.tag || "…";
    let billBlock = "";
    if (bill) {
      billBlock =
        '<div class="bill-eye">👁️</div>' +
        '<div class="elo-big">' + (bill.revealed ? bill.revealed : "???") + "<small>ELO</small></div>" +
        (bill.revealed
          ? '<p class="mystery-line">Sır çözüldü. Bill ' + bill.revealed + " ELO ile oynuyormuş.</p>"
          : '<p class="mystery-line">ELO 1501–2000 arasında rastgele. Maç sonunda öğreneceksin.</p>') +
        (bill.lightning_square ? '<div class="pocket lightning">⚡ Şarjlı taş: ' + bill.lightning_square + " — engellenemez!</div>" : "") +
        (bill.knight_double ? '<div class="pocket lightning">♞ At iki kez üst üste oynayabilir.</div>' : "") +
        (bill.pocket ? '<div class="pocket">♚ Cebinde taşlaştırılmış bir şah var. Seninki.</div>' : "");
    }
    sidePanel.innerHTML =
      '<div class="panel">' +
      '<div class="panel-head"><div class="avatar">' + (opp.avatar || "🤖") + "</div><div><b>" + (opp.name || "Rakip") +
      "</b><span>" + (opp.tag || "") + "</span></div></div>" +
      billBlock +
      (bill ? "<h4>Bill diyor ki</h4>" : "<h4>Rakip diyor ki</h4>") +
      '<div class="speech"><span class="ron-name">' + (opp.name || "Rakip") + ":</span> \"" + quote + "\"</div>" +
      (bill
        ? '<details class="rules"><summary>Bill Cipher hakkında uyarılar</summary><ul>' +
          "<li>İlk şahını ona çekersen taşını ister. El sıkışırsan taş Bill'e geçer.</li>" +
          "<li>O sana ilk şah çektiğinde taşını şarj etmek ister. Kabul edersen o taş engellenemez.</li>" +
          "<li>İlk şahı atla çekerse atı iki kez üst üste oynayabilir.</li>" +
          "<li>Oyun devam ederken Bill'in şahı dışında oynayabileceği taşı kalmadığında şans ister. El sıkışırsan taşlarının rengi değişir ve hepsi Bill'in olur.</li>" +
          "<li>Berabere kaldığı bütün durumlarda el sıkışmak isterse el sıkışırsan taşların rengini değiştirir ve Bill kazanır. Reddedersen berabere biter.</li>" +
          "<li>Kaybederse tahtayı moleküllerine ayırır; sonra rövanş ister. El sıkışırsan Bill'in taşları vezir olur.</li>" +
          "<li>Kazanırsa şahını taşa çevirip cebine atar.</li>" +
          "</ul></details>"
        : "") +
      "</div>";
  }

  function pips(count) {
    let html = "";
    for (let i = 0; i < 3; i++) html += '<i class="' + (i < count ? "on" : "") + '"></i>';
    return html;
  }

  function renderCardPanel() {
    const card = state.card;
    if (!card) return;
    const last = card.last;
    const info = last !== null && last !== undefined ? CARD_INFO[last] : null;
    const moverName = card.mover === "white" ? "Beyaz" : "Siyah";
    const logItems = (card.log || []).slice().reverse().map(function (item) {
      const who = item.who === "white" ? "♔" : "♚";
      return "<span>" + who + (item.card === null ? " şah avı" : " → " + item.card) + "</span>";
    }).join("");
    const canDraw = !card.drawn && !state.result;

    sidePanel.innerHTML =
      '<div class="panel">' +
      '<div class="panel-head"><div class="avatar">🃏</div><div><b>Kart Destesi</b><span>0–3 arası hamle hakkı</span></div></div>' +
      '<div class="card-stage">' +
      '<div class="deck" id="deck" role="button" tabindex="0" aria-label="Kart çek"><span class="glyph">✦</span><span class="deck-label">çek</span></div>' +
      '<div class="drawn-card" id="drawnCard">' +
      (info
        ? "<div><b>" + last + '</b><div class="card-name">' + info.name + '</div><div class="card-joke">' + info.joke + "</div></div>"
        : "Kart çek. Kader seni bekliyor.") +
      "</div></div>" +
      '<div class="pips" id="pips">' + pips(card.remaining) + "</div>" +
      '<button class="btn small" id="drawCard" type="button" ' + (canDraw ? "" : "disabled") + ">🃏 Kart Çek</button>" +
      "<h4>Sıra</h4><p style=\"font-size:13px;margin:0\">" + moverName + " oynuyor" +
      (card.remaining > 0 ? " · kalan hamle: " + card.remaining : "") + "</p>" +
      "<h4>Son kartlar</h4><div class=\"card-log\">" + (logItems || '<span>henüz kart yok</span>') + "</div>" +
      '<details class="rules"><summary>Kurallar (kısa ve acımasız)</summary><ul>' +
      "<li>Sıradaki oyuncu bir kart çeker.</li>" +
      "<li>Kart 1, 2 veya 3 ise o kadar hamleyi art arda yaparsın.</li>" +
      "<li>Kart 0 ise hiç hamle yapamazsın, sıra rakibe geçer.</li>" +
      "<li>Rakibin şahını alabilirsen oyun biter. Buna şah avı denir.</li>" +
      "<li>Şah çekilmişken hamle yapmak zorunludur. Klasik kural.</li>" +
      "</ul></details>" +
      "</div>";
  }

  function renderClassicPanel() {
    const isMega = mode === "mega";
    sidePanel.innerHTML =
      '<div class="panel">' +
      '<div class="panel-head"><div class="avatar">' + (isMega ? "🌌" : "♟") + "</div><div><b>" +
      (isMega ? "MEGA Satranç" : "Klasik Satranç") + "</b><span>" +
      (isMega ? "16×16 · iki kişi · dev kadro" : "aynı ekranda iki oyuncu") + "</span></div></div>" +
      '<div class="speech">Sıra: <b>' + (state.turn === "white" ? "Beyaz" : "Siyah") + "</b>. " +
      (state.check ? "Şah tehdit altında!" : "Tahtayı paylaşın, hamlenizi yapın.") + "</div>" +
      '<div class="hint-line">' + (isMega ? "♔ Her tarafta 4 kale, 4 at, 4 fil, 3 vezir, 1 şah ve 16 piyon." : "♔ Beyaz <b>başlar</b>") +
      '<span class="eval">' + (isMega ? "16×16 kare" : "standart kurallar") + "</span></div>" +
      '<details class="rules"><summary>' + (isMega ? "MEGA kuralları" : "Hatırlatma") + "</summary><ul>" +
      (isMega
        ? "<li>Tahta 16×16'dır, kareler a1'den p16'ya gider.</li>" +
          "<li>Diziliş: K K A A V F F V Ş F F V A A K K (K=kale, A=at, V=vezir, F=fil, Ş=şah).</li>" +
          "<li>Taşlar: 4 kale, 4 at, 4 fil, 3 vezir, 1 şah, 16 piyon. Tek sıra taş ve tek sıra 16 piyonla başlar (her tarafta 32 taş).</li>" +
          "<li>Piyonlar açılışta 1, 2, 3 veya 4 kare ileri gidebilir (yol boşsa).</li>" +
          "<li>Piyonlar son sırada vezir, kale, fil veya ata terfi eder.</li>" +
          "<li>Rok ve geçerken alma yoktur. Diğer standart kurallar geçerlidir.</li>"
        : "<li>Şahı tehditten kurtarmadan hamle yapılamaz.</li>" +
          "<li>Piyon son sıraya ulaşınca terfi eder (varsayılan: vezir).</li>" +
          "<li>Şah mat olan taraf kaybeder.</li>" +
          "<li>Geri Al düğmesi son hamleyi siler.</li>") +
      "</ul></details></div>";
  }

  function enhRulesHtml() {
    return (
      '<li><b>🟢 Pasif ögeler (stoklanır, istediğin zaman kullanılır):</b></li>' +
      "<li><b>🛡️ Kalkan (%20):</b> Şahını düşük değerli tehditlerden korur. Piyon (1), at (3), fil (3) ve Koruma (3) tek başına şah çekemez; kalkan şahı yemeyi de engeller. Tehditler toplanır: iki at/fil birlikte 6 eder ve kalkanı deler. Kale (5) veya vezir (9) tek başına deler. Kalkan kırılınca bir daha çalışmaz. Kalkanın varsa bir daha Kalkan gelmez; %20'si diğer ögelere orantılı dağıtılır.</li>" +
      "<li><b>🪙 Paralı Asker Teslimatı (%10):</b> Kale, fil veya at seç, istediğin boş kareye koy. Taşın olduğu kareye ya da Korumanın üstüne konamaz. Koyulduğu anda şah tehdit edemez. Piyon kaldırıldı.</li>" +
      "<li><b>🧱 Duvar Ustaları (%10):</b> Düz bir çizgide yan yana 3 boş kareye sur ör (yatay veya dikey). Duvar iki taraf için de engeldir; at üzerinden atlar. İkinizin toplam 10 hamlesi sonunda duvar yıkılır.</li>" +
      '<li><b>🔴 Aktif ögeler (sıra sana gelince kullanmak zorundasın; hamle sayılmaz, Işınlanma hariç):</b></li>' +
      "<li><b>😡 Öfke İksiri (%15):</b> Öfkelendirdiğin taşı 2 kez art arda oynarsın. İlk hamle şah çekerse ikinci hamle olmaz. Öfkeli taş yerine başka taş oynarsan öfke biter.</li>" +
      "<li><b>🌀 Işınlanma (%15):</b> Şah hariç seçtiğin taşı istediğin boş kareye taşı. Kendi taşın olur ya da rakibin şah olmayan ve korunmayan taşı. Rakip taşı korunuyorsa ışınlanmaz. Işınlandığı an şah tehdit edebilir, hatta mat edebilir. Işınlanma hamle sayılır ve sıra rakibe geçer.</li>" +
      "<li><b>❄️ Zemheri Büyüsü (%7):</b> 3 büyüyü 3 ayrı rakip taşa atarsan her biri senin bir sonraki hamlende oynayamaz. 3 büyüyü aynı taşa atarsan o taş 3 hamlesi boyunca oynayamaz. Hamle sayılmaz. Kalan hamle yoksa pat veya mat olabilir.</li>" +
      "<li><b>🪞 Sihirli Ayna (%10):</b> Şah hariç bir taşını seç, yanındaki boş kareye klonunu çıkar. Klon 3 hamlen boyunca yaşar, sonra kaybolur. Aynı saldırılara sahiptir. Klonu yemek için taşın içinden geçmek gerekir: klonun arkasındaki kareye tıkla. Piyon klonu son sıraya varınca terfi etmeden kaybolur. Hamle sayılmaz.</li>" +
      "<li><b>✝️ Deus Vult (%1):</b> Sonraki 3 hamlen boyunca şah çektiğin ilk an şah mat olur. Tehdit değeri ne olursa olsun kalkanı kırar. Kazanınca taşların altın sarısına döner.</li>" +
      '<li><b>🟡 Yarı aktif ögeler (süreli):</b></li>' +
      "<li><b>🛡 Kraliyet Korumaları (%7):</b> Rakibin 10 hamlesi boyunca, en fazla 3 kez, şahını tehdit eden taşın üstüne Koruma indir. Koruma hamle sayılmaz. Koruma şah gibi hareket eder ve komşu her taşı yiyebilir; tehdit değeri 3'tür. Süre birikir, üst sınır 20'dir; artan kısım boşa gider.</li>" +
      "<li><b>🦫 Köstebekler (%5):</b> 2 köstebek hakkı. Rakip taşın (veya rakibin Korumasının) altından çıkar ve o kare senin Koruman olur. Taşın sana bitişik olmaması gerekir. Köstebek şahın altından çıkmaz. Sonraki ödüle kadar kullanılmazsa kaçar.</li>"
    );
  }

  function renderEnhancedPanel() {
    const e = state.enhanced;
    if (!e) return;
    const turn = e.turn;
    const turnName = turn === "w" ? "Beyaz" : "Siyah";
    const itemInfo = e.items || {};
    const probs = e.probs || {};
    function cname(c) { return c === "w" ? "Beyaz" : "Siyah"; }
    function icon(k) { return (itemInfo[k] && itemInfo[k].icon) || "✨"; }
    function nm(k) { return (itemInfo[k] && itemInfo[k].name) || k; }
    const CAT_TITLES = {
      passive: "🟢 Pasif · istediğin zaman kullan, stoklanır",
      active: "🔴 Aktif · sıra gelince kullanmak zorunlu",
      semi: "🟡 Yarı aktif · süreli",
    };

    function heldFor(color) {
      const out = { passive: [], active: [], semi: [] };
      const stock = e.stock[color] || { mercenary: 0, walls: 0 };
      const act = e.active[color] || {};
      if (e.shield[color]) out.passive.push({ key: "shield", count: 1, note: "Şah kalkanı açık: 5 puan altı tehdit işlemez, şah yeme de engellenir." });
      if (stock.mercenary > 0) out.passive.push({ key: "mercenary", count: stock.mercenary, note: "Boş kareye kale, fil veya at koy." });
      if (stock.walls > 0) out.passive.push({ key: "walls", count: stock.walls, note: "Düz bir çizgide 3 boş kareye duvar ör (10 hamle)." });
      if (act.rage > 0) out.active.push({ key: "rage", count: act.rage, note: "Bu hamlede taşın 2 kez oynar (şah çekerse 2. hamle yok)." });
      if (act.deus > 0) out.active.push({ key: "deus", count: act.deus, note: "Sonraki 3 hamlede şah çekersen anında mat; kalkanı kırar." });
      if (act.mirror > 0) out.active.push({ key: "mirror", count: act.mirror, note: "Bir taşının yanındaki boş kareye klonunu çıkar (3 hamle yaşar)." });
      if (act.freeze > 0) out.active.push({ key: "freeze", count: act.freeze, note: "3 rakip taşı dondur; aynı taşa 3 kez seçersen 3 hamle donar." });
      if (act.teleport > 0) out.active.push({ key: "teleport", count: act.teleport, note: "Şah dışında bir taşı boş bir kareye ışınla (hamle sayılır)." });
      if (e.moles[color] > 0) out.semi.push({ key: "moles", count: e.moles[color], note: "Sonraki ödüle kadar kullan, yoksa kaçar." });
      if ((e.guard_window[color] || 0) > 0 || (e.guard_left[color] || 0) > 0 || (e.guards[color] || []).length) {
        out.semi.push({ key: "guards", count: e.guard_left[color] || 0, note: "Pencere: " + (e.guard_window[color] || 0) + " rakip hamle · kalan indirme: " + (e.guard_left[color] || 0) + " · sahada " + (e.guards[color] || []).length + " Koruma" });
      }
      return out;
    }

    function actionButton(key, color) {
      if (color !== turn || state.result) return "";
      if (key === "shield" || key === "guards") return "";
      const pa = pendingAction;
      let activeCls = "";
      if (pa) {
        if (pa.type === key || (key === "mercenary" && (pa.type === "mercenary" || pa.type === "mercenary-choice")) || (key === "moles" && pa.type === "mole")) activeCls = " active";
      }
      const labels = {
        mercenary: "Yerleştir", walls: "Duvar ör", rage: "Kullan", deus: "Kullan",
        mirror: "Ayna çıkar", freeze: "Büyü yap", teleport: "Işınlan", moles: "Köstebek çıkar",
      };
      return '<button class="btn tiny' + activeCls + '" data-enh-use="' + key + '" type="button">' + labels[key] + "</button>";
    }

    function colorBlock(color, interactive) {
      const held = heldFor(color);
      let html = '<div class="enh-side ' + color + (color === turn && !state.result ? " is-turn" : "") + '">' +
        '<div class="enh-side-head"><b class="' + color + '">' + cname(color) + "</b>" + (color === turn && !state.result ? "<span>sıra</span>" : "") + "</div>";
      ["passive", "active", "semi"].forEach(function (cat) {
        const list = held[cat];
        if (!list.length) return;
        html += '<div class="enh-cat ' + cat + '"><div class="enh-cat-title">' + CAT_TITLES[cat] + "</div>";
        list.forEach(function (it) {
          const must = cat === "active" && e.must_use && e.must_use.indexOf(it.key) >= 0 ? " must" : "";
          html += '<div class="enh-item' + must + '"><span class="enh-item-ic">' + icon(it.key) + "</span>" +
            '<span class="enh-item-main"><b>' + nm(it.key) + (it.count > 1 ? " ×" + it.count : "") + "</b><em>" + it.note + "</em></span>" +
            (interactive ? actionButton(it.key, color) : "") + "</div>";
        });
        if (cat === "semi" && interactive && !state.result && e.in_check && (e.guard_window[color] || 0) > 0 && (e.guard_left[color] || 0) > 0 && (e.checking || []).length) {
          html += '<div class="enh-guard-row">' + e.checking.map(function (sq) {
            return '<button class="btn tiny" data-enh-guard="' + sq + '" type="button">Koruma indir: ' + sq + "</button>";
          }).join("") + "</div>";
        }
        html += "</div>";
      });
      if (!held.passive.length && !held.active.length && !held.semi.length) {
        html += '<div class="enh-empty">Ögesi yok.</div>';
      }
      return html + "</div>";
    }

    function probRows(color) {
      const p = probs[color] || {};
      const keys = Object.keys(itemInfo).filter(function (k) { return p[k] !== undefined; });
      keys.sort(function (a, b) { return (p[b] || 0) - (p[a] || 0); });
      return keys.map(function (k) {
        return '<span class="enh-prob">' + icon(k) + " " + nm(k) + " <b>%" + (Math.round((p[k] || 0) * 100) / 100) + "</b></span>";
      }).join("");
    }

    let pendingHtml = "";
    const pa = pendingAction;
    if (pa && !state.result) {
      let hint = "";
      if (pa.type === "mercenary-choice") {
        hint = '🪙 <b>Paralı Asker Teslimatı:</b> ' + turnName + ", alacağın taşı seç.<div class=\"enh-btn-row\">" +
          ["r", "b", "n"].map(function (k) {
            return '<button class="btn small" data-enh-piece="' + k + '" type="button">' + GLYPH[k] + " " + RUS[k] + "</button>";
          }).join("") + "</div>";
      } else if (pa.type === "mercenary") {
        hint = "🪙 <b>" + (RUS[pa.piece] || "") + "</b> seçildi. Boş bir kareye tıkla (şah tehdit edemez).";
      } else if (pa.type === "mole") {
        hint = "🦫 Hedef seç: sana bitişik olmayan bir rakip taşa tıkla.";
      } else if (pa.type === "teleport") {
        hint = pa.from ? "🌀 <b>" + pa.from + "</b> seçildi. Boş bir kareye tıkla." : "🌀 Işınlanacak taşa tıkla (şah hariç; rakip taş korunuyorsa olmaz).";
      } else if (pa.type === "mirror") {
        hint = pa.from ? "🪞 <b>" + pa.from + "</b> seçildi. Yanındaki boş bir kareye tıkla." : "🪞 Klonunu çıkaracağın kendi taşına tıkla (şah hariç).";
      } else if (pa.type === "freeze") {
        hint = "❄️ Donduracağın rakip taşlara tıkla (" + pa.picks.length + "/3) — aynı taşa üç kez de olur.";
      } else if (pa.type === "walls") {
        hint = "🧱 Duvar için 3 boş kare seç (" + pa.picks.length + "/3) — düz ve bitişik olmalı.";
      }
      if (hint) pendingHtml = '<div class="enh-action">' + hint + ' <button class="btn small secondary" id="enhCancel" type="button">Vazgeç</button></div>';
    }

    const must = e.must_use || [];
    sidePanel.innerHTML =
      '<div class="panel enhanced-panel">' +
      '<div class="panel-head"><div class="avatar">✨</div><div><b>Güçlendirilmiş Satranç</b><span>' +
      (e.in_check ? "Şah tehdidi!" : "Sıra: " + turnName) + "</span></div></div>" +
      '<div class="enh-turn">Sıra: <b class="' + (turn === "w" ? "w" : "b") + '">' + turnName + "</b>" +
      (e.in_check ? ' <span class="enh-check">ŞAH!</span>' : "") +
      '<span class="enh-next">Sonraki öge: ' + (e.next_item || 5) + " hamle</span></div>" +
      (must.length ? '<div class="enh-must-note">⚠ Aktif ögeni kullanmadan hamle yapamazsın: ' + must.map(function (k) { return icon(k) + " " + nm(k); }).join(", ") + "</div>" : "") +
      pendingHtml +
      colorBlock(turn, true) +
      colorBlock(turn === "w" ? "b" : "w", false) +
      '<details class="rules"><summary>Şans oranları</summary>' +
      '<div class="enh-probs"><div><b class="w">Beyaz</b>' + probRows("w") + '</div><div><b class="b">Siyah</b>' + probRows("b") + "</div></div>" +
      '<div class="enh-prob-note">Kalkan dolu olan oyuncuya Kalkan tekrar gelmez; %20\'si diğer ögelere orantılı dağıtılır.</div></details>' +
      '<details class="rules"><summary>Ögelerin özellikleri</summary><ul>' + enhRulesHtml() + "</ul></details>" +
      "</div>";
  }

  async function sendEnhancedAction(payload) {
    if (busy || animatingFx || !state) return;
    busy = true;
    const res = await postJSON("/api/game/enhanced/action", Object.assign({ game_id: state.id }, payload));
    busy = false;
    if (!res.ok) {
      toast(res.error || "İşlem olmadı.");
      if (pendingAction) {
        if (payload.action === "freeze" || payload.action === "walls") pendingAction.picks = [];
        else if (payload.action === "teleport" || payload.action === "mirror") pendingAction.from = null;
      }
      renderSide();
      renderBoard(true);
      return;
    }
    const fx = res.fx;
    const hideMap = { guard: "square", mole: "square", mercenary: "square", mirror: "square", teleport: "to" };
    const hideSq = fx && hideMap[fx.type] ? fx[hideMap[fx.type]] : null;
    const animTypes = { guard: 1, mole: 1, mercenary: 1, teleport: 1, mirror: 1, freeze: 1, walls: 1 };
    state = res.state;
    pendingAction = null;
    selected = null;
    if (res.message) toast(res.message);
    if (fx && animTypes[fx.type]) {
      // Animasyon bitmeden yeni taş/klon/duvar hedefte görünmez; sonra açılır.
      animatingFx = true;
      hiddenFxSquare = hideSq;
      render();
      renderBoard(true);
      playEnhancedFx(fx, function () {
        animatingFx = false;
        hiddenFxSquare = null;
        render();
        renderBoard(true);
      });
    } else {
      render();
      if (fx) playEnhancedFx(fx);
    }
  }

  /* ---------------- Güçlendirilmiş: alt öge bildirimi + efektler ---------------- */
  let lastFeedKey = "";
  let lastGrantKey = "";

  function renderEnhFeed() {
    if (!enhFeed) return;
    const e = state && state.enhanced;
    if (mode !== "enhanced" || !e || !state) {
      enhFeed.hidden = true;
      return;
    }
    enhFeed.hidden = false;
    const itemInfo = e.items || {};
    const rec = e.recent;
    const grantKey = rec ? rec.ply + ":" + rec.items.w + ":" + rec.items.b : "";
    const animate = grantKey !== "" && grantKey !== lastGrantKey;
    const key = grantKey + "|" + (e.next_item || 0) + "|" + (e.log ? e.log.length : 0) + "|" + (rec ? rec.ply : "");
    if (key === lastFeedKey) return;
    lastFeedKey = key;
    lastGrantKey = grantKey;
    let grant = "";
    if (rec && rec.items) {
      grant = ["w", "b"].map(function (c) {
        const k = rec.items[c];
        const info = itemInfo[k] || { name: k, icon: "✨" };
        return '<div class="enh-feed-item ' + c + (animate ? " pop" : "") + '"><span class="who">' + (c === "w" ? "Beyaz" : "Siyah") + '</span><span class="got">' + info.icon + " " + info.name + "</span></div>";
      }).join("");
    }
    const logs = (e.log || []).slice(-4).reverse().map(function (l) {
      return '<span class="enh-feed-log ' + (l.kind || "") + '">' + (l.icon || "") + " " + (l.color === "w" ? "Beyaz" : "Siyah") + ": " + l.name + "</span>";
    }).join("");
    enhFeed.innerHTML =
      '<div class="enh-feed-head"><b>🎁 Verilen ögeler</b><span>Sonraki ögeler ' + (e.next_item || 5) + " hamle sonra</span></div>" +
      (grant || '<div class="enh-feed-none">Henüz öge verilmedi. Her 5 hamlede bir ikinize de bir öge gelir.</div>') +
      (logs ? '<div class="enh-feed-logs">' + logs + "</div>" : "");
    if (animate) {
      enhFeed.querySelectorAll(".enh-feed-item").forEach(function (n, i) {
        n.style.animationDelay = (i * 160) + "ms";
      });
    }
  }

  function enhCellRect(sq) {
    if (!boardEl) return null;
    const cell = boardEl.querySelector('[data-sq="' + sq + '"]');
    if (!cell) return null;
    const r = cell.getBoundingClientRect();
    return { cell: cell, w: r.width, h: r.height, cx: r.left + r.width / 2, cy: r.top + r.height / 2 };
  }

  function fxNode(cls, html) {
    const node = el("div", "enh-fx " + cls, html);
    document.body.appendChild(node);
    return node;
  }

  function finishFx(node, done, delay) {
    setTimeout(function () {
      node.remove();
      if (typeof done === "function") done();
    }, delay);
  }

  function animateParachute(sq, color, done) {
    const info = enhCellRect(sq);
    if (!info) { if (typeof done === "function") done(); return; }
    const node = fxNode("para-fx", '<span class="para-canopy">🪂</span><span class="piece ' + color + ' guard para-guard">' + GLYPH.g + "</span>");
    node.style.left = info.cx + "px";
    node.style.top = (info.cy - info.h * 0.5) + "px";
    node.style.fontSize = info.h * 0.62 + "px";
    spawnParticles(info.cx, info.cy, 16, ["#ffd479", "#ffe9a8", "#ffffff"]);
    sfx.click();
    finishFx(node, done, 1600);
  }

  function animateMercenary(sq, piece, color, done) {
    const info = enhCellRect(sq);
    if (!info) { if (typeof done === "function") done(); return; }
    const node = fxNode("merc-fx", '<span class="merc-coin">🪙</span><span class="piece ' + color + ' merc-piece">' + (GLYPH[piece] || "♟") + "</span>");
    node.style.left = info.cx + "px";
    node.style.top = (info.cy - info.h * 0.5) + "px";
    node.style.fontSize = info.h * 0.72 + "px";
    spawnParticles(info.cx, info.cy, 20, ["#ffd479", "#ffb347", "#ffffff"]);
    sfx.capture();
    finishFx(node, done, 1400);
  }

  function animateMole(sq, color, done) {
    const info = enhCellRect(sq);
    if (!info) { if (typeof done === "function") done(); return; }
    const node = fxNode("mole-fx", '<span class="mole-dirt d1">🟫</span><span class="mole-dirt d2">🟫</span><span class="mole-dirt d3">🟫</span><span class="mole-body">🦫</span>');
    node.style.left = info.cx + "px";
    node.style.top = (info.cy - info.h * 0.5) + "px";
    node.style.fontSize = info.h * 0.6 + "px";
    spawnParticles(info.cx, info.cy, 16, ["#8b5a2b", "#b07a3c", "#5c3a1a"]);
    sfx.capture();
    finishFx(node, done, 1550);
  }

  function goldenVictory(colorKey) {
    boardEl.classList.remove("golden-w", "golden-b");
    boardEl.classList.add(colorKey === "w" ? "golden-w" : "golden-b");
    glitchTitle("DEUS VULT!");
    const r = boardEl.getBoundingClientRect();
    spawnParticles(r.left + r.width / 2, r.top + r.height / 2, 70, ["#ffd54a", "#ffe9a8", "#ffb347", "#ffffff"]);
  }

  /* --- Işınlanma: girdap portalları arasında ışık huzmesiyle taşınma --- */
  function animateTeleport(fx, done) {
    const a = enhCellRect(fx.from);
    const b = enhCellRect(fx.to);
    if (!a || !b || !fx.kind) { if (typeof done === "function") done(); return; }
    const glyph = GLYPH[fx.kind] || "";
    const portalHtml = '<i class="ring r1"></i><i class="ring r2"></i><i class="ring r3"></i><b class="tp-vortex">🌀</b>';
    const src = fxNode("tp-portal", portalHtml);
    src.style.left = a.cx + "px";
    src.style.top = a.cy + "px";
    src.style.fontSize = a.w * 0.82 + "px";
    const dst = fxNode("tp-portal tp-dest", portalHtml + '<span class="tp-flash"></span>');
    dst.style.left = b.cx + "px";
    dst.style.top = b.cy + "px";
    dst.style.fontSize = b.w * 0.82 + "px";
    const node = fxNode("tp-piece piece " + fx.color, glyph);
    node.style.left = a.cx + "px";
    node.style.top = a.cy + "px";
    node.style.fontSize = a.h * 0.8 + "px";
    const dx = b.cx - a.cx;
    const dy = b.cy - a.cy;
    const lift = Math.min(100, 36 + Math.abs(dx) * 0.12);
    spawnParticles(a.cx, a.cy, 16, ["#63e6ff", "#a68cff", "#ffffff"]);
    sfx.click();
    setTimeout(function () {
      src.classList.add("closing");
      dst.classList.add("opening");
      const frames = [
        { transform: "translate(-50%, -50%) translate(0px, 0px) scale(.3) rotate(-30deg)", opacity: 0.15, filter: "blur(4px) brightness(2.4)" },
        { transform: "translate(-50%, -50%) translate(" + (dx * 0.42) + "px," + (dy * 0.42 - lift) + "px) scale(1.45) rotate(60deg)", opacity: 1, filter: "blur(0px) brightness(1.7)", offset: 0.55 },
        { transform: "translate(-50%, -50%) translate(" + dx + "px," + dy + "px) scale(.22) rotate(200deg)", opacity: 0.3, filter: "blur(3px) brightness(2.6)" },
      ];
      if (node.animate) {
        node.animate(frames, { duration: 780, easing: "cubic-bezier(.45,.05,.25,1)", fill: "forwards" });
      } else {
        node.style.transition = "transform .78s cubic-bezier(.45,.05,.25,1), opacity .78s";
        node.style.transform = "translate(-50%, -50%) translate(" + dx + "px," + dy + "px) scale(.25) rotate(160deg)";
        node.style.opacity = "0";
      }
    }, 210);
    setTimeout(function () {
      spawnParticles(b.cx, b.cy, 30, ["#63e6ff", "#a68cff", "#ffffff", "#ff7ad9"]);
      sfx.capture();
    }, 900);
    finishFx(src, null, 1250);
    finishFx(dst, null, 1800);
    finishFx(node, done, 1080);
  }

  /* --- Zemheri Büyüsü: buz kristalleri ve donma dalgası --- */
  function animateFreeze(fx, done) {
    const all = fx.squares || [];
    const squares = all.filter(function (s, i, arr) { return arr.indexOf(s) === i; });
    if (!squares.length) { if (typeof done === "function") done(); return; }
    let left = squares.length;
    const finish = function () { left -= 1; if (left <= 0 && typeof done === "function") done(); };
    squares.forEach(function (sq, i) {
      const info = enhCellRect(sq);
      if (!info) { finish(); return; }
      const count = all.filter(function (s) { return s === sq; }).length;
      const node = fxNode("freeze-fx",
        '<span class="fz-aura"></span><span class="fz-rune">❄️</span>' +
        (count > 1 ? '<span class="fz-count">×' + count + "</span>" : "") +
        '<i class="ice-shard s1"></i><i class="ice-shard s2"></i><i class="ice-shard s3"></i>' +
        '<i class="ice-shard s4"></i><i class="ice-shard s5"></i><i class="ice-shard s6"></i>');
      node.style.left = info.cx + "px";
      node.style.top = info.cy + "px";
      node.style.width = info.w + "px";
      node.style.height = info.h + "px";
      node.style.fontSize = info.w * 0.72 + "px";
      node.style.setProperty("--d", (i * 150) + "ms");
      setTimeout(function () {
        spawnParticles(info.cx, info.cy, 14, ["#bfe9ff", "#7fd4ff", "#ffffff", "#63e6ff"]);
        sfx.check();
      }, i * 150 + 140);
      finishFx(node, finish, 1500 + i * 150);
    });
  }

  /* --- Sihirli Ayna: cam parlaması, halka ve klon --- */
  function animateMirror(fx, done) {
    const info = enhCellRect(fx.square);
    if (!info) { if (typeof done === "function") done(); return; }
    const glyph = GLYPH[fx.kind] || "";
    const node = fxNode("mirror-fx",
      '<span class="mir-floor"></span><span class="mir-ripple r1"></span><span class="mir-ripple r2"></span>' +
      '<span class="mir-glass">🪞</span><span class="piece ' + fx.color + ' mir-clone">' + glyph + "</span>" +
      '<span class="mir-shine"></span>');
    node.style.left = info.cx + "px";
    node.style.top = info.cy + "px";
    node.style.width = info.w + "px";
    node.style.height = info.h + "px";
    node.style.fontSize = info.w * 0.7 + "px";
    spawnParticles(info.cx, info.cy, 18, ["#dff6ff", "#a68cff", "#ffffff", "#ff9ad9"]);
    sfx.click();
    finishFx(node, done, 1250);
  }

  /* --- Duvar Ustaları: tuğlalar sırayla yükselir --- */
  function animateWalls(fx, done) {
    const squares = fx.squares || [];
    if (!squares.length) { if (typeof done === "function") done(); return; }
    let left = squares.length;
    const finish = function () { left -= 1; if (left <= 0 && typeof done === "function") done(); };
    squares.forEach(function (sq, i) {
      const info = enhCellRect(sq);
      if (!info) { finish(); return; }
      const node = fxNode("wall-fx",
        '<span class="wf-dust"></span><span class="wf-course c1"><i></i><i></i></span>' +
        '<span class="wf-course c2"><i></i><i></i></span><span class="wf-course c3"><i></i><i></i></span>');
      node.style.left = info.cx + "px";
      node.style.top = info.cy + "px";
      node.style.width = info.w + "px";
      node.style.height = info.h + "px";
      node.style.setProperty("--d", (i * 120) + "ms");
      setTimeout(function () {
        spawnParticles(info.cx, info.cy + info.h * 0.3, 10, ["#c9a27a", "#8b6b4a", "#f0e0c8"]);
        sfx.capture();
      }, i * 120 + 220);
      finishFx(node, finish, 1300 + i * 120);
    });
  }

  function playEnhancedFx(fx, done) {
    if (!fx) { if (typeof done === "function") done(); return; }
    if (fx.type === "teleport") { animateTeleport(fx, done); return; }
    if (fx.type === "freeze") { animateFreeze(fx, done); return; }
    if (fx.type === "mirror") { animateMirror(fx, done); return; }
    if (fx.type === "walls") { animateWalls(fx, done); return; }
    if (fx.type === "activate") {
      const r = boardEl.getBoundingClientRect();
      spawnParticles(r.left + r.width / 2, r.top + r.height / 2, 26,
        fx.item === "deus" ? ["#ffe9a8", "#ffd54a", "#ffffff"] : ["#ff8a8a", "#ffb347", "#ffffff"]);
      if (typeof done === "function") done();
      return;
    }
    if (!fx.square) { if (typeof done === "function") done(); return; }
    if (fx.type === "guard") animateParachute(fx.square, fx.color, done);
    else if (fx.type === "mole") animateMole(fx.square, fx.color, done);
    else if (fx.type === "mercenary") animateMercenary(fx.square, fx.piece, fx.color, done);
    else {
      if (fx.type === "capture") {
        const info = enhCellRect(fx.square);
        if (info) spawnParticles(info.cx, info.cy, 14, ["#ffd479", "#ffe9a8", "#ffffff"]);
      }
      if (typeof done === "function") done();
    }
  }

  function handlePendingAction(sq) {
    if (!pendingAction || !state.enhanced || animatingFx) return;
    const e = state.enhanced;
    const piece = state.squares[sq];
    const pa = pendingAction;
    if (pa.type === "mercenary") {
      sendEnhancedAction({ action: "mercenary", piece: pa.piece, square: sq });
      return;
    }
    if (pa.type === "mole") {
      sendEnhancedAction({ action: "mole", square: sq });
      return;
    }
    if (pa.type === "teleport") {
      if (!pa.from) {
        if (!piece || piece.clone || piece.t === "g") { toast("Işınlanacak bir taş seç."); return; }
        if (piece.t === "k") { toast("Şah ışınlanamaz."); return; }
        pa.from = sq;
        renderSide();
        renderBoard(true);
        return;
      }
      if (sq === pa.from) { pa.from = null; renderSide(); renderBoard(true); return; }
      if (piece) {
        if (piece.t === "g") { toast("Korumanın olduğu kare boş değil."); return; }
        if (!piece.clone && piece.t !== "k") { pa.from = sq; renderSide(); renderBoard(true); return; }
        toast("Boş bir kare seç.");
        return;
      }
      sendEnhancedAction({ action: "teleport", from: pa.from, to: sq });
      return;
    }
    if (pa.type === "mirror") {
      if (!pa.from) {
        if (!piece || piece.clone || piece.t === "g") { toast("Kendi taşını seç."); return; }
        if (piece.c !== e.turn) { toast("Kendi taşını seçmelisin."); return; }
        if (piece.t === "k") { toast("Şahın aynası olmaz."); return; }
        pa.from = sq;
        renderSide();
        renderBoard(true);
        return;
      }
      if (sq === pa.from) { pa.from = null; renderSide(); renderBoard(true); return; }
      if (piece) { toast("Yanındaki boş bir kareye tıkla."); return; }
      sendEnhancedAction({ action: "mirror", from: pa.from, to: sq });
      return;
    }
    if (pa.type === "freeze") {
      if (!piece || piece.c === e.turn) { toast("Rakip bir taş seç."); return; }
      if (pa.picks.length >= 3) return;
      pa.picks.push(sq);
      if (pa.picks.length >= 3) sendEnhancedAction({ action: "freeze", squares: pa.picks.slice() });
      else { renderSide(); renderBoard(true); }
      return;
    }
    if (pa.type === "walls") {
      if (piece) { toast("Duvar sadece boş kareye örülür."); return; }
      if ((e.walls || []).some(function (w) { return (w.squares || []).indexOf(sq) >= 0; })) { toast("Orada zaten duvar var."); return; }
      const idx = pa.picks.indexOf(sq);
      if (idx >= 0) { pa.picks.splice(idx, 1); renderSide(); renderBoard(true); return; }
      if (pa.picks.length >= 3) return;
      pa.picks.push(sq);
      if (pa.picks.length >= 3) sendEnhancedAction({ action: "walls", squares: pa.picks.slice() });
      else { renderSide(); renderBoard(true); }
      return;
    }
  }

  /* ---------------- Hamle kaydı ---------------- */
  function renderMoves() {
    if (!state) return;
    const history = state.history || [];
    moveCount.textContent = history.length + " hamle";
    if (!history.length) {
      movesList.innerHTML = '<div class="empty">Henüz hamle yok. İlk hamle senin.</div>';
      return;
    }
    movesList.innerHTML = history.map(function (m, i) {
      const sym = m.color === "white" ? "♔" : "♚";
      const cls = m.color === "white" ? "w" : "b";
      return '<div class="mv' + (i === history.length - 1 ? " last" : "") + '">' +
        '<span class="n">' + (i + 1) + ".</span>" +
        '<span class="sym ' + cls + '">' + sym + "</span>" +
        "<span>" + m.san + "</span></div>";
    }).join("");
    movesList.scrollTop = movesList.scrollHeight;
  }

  function updateButtons() {
    const blocked = !state || !!state.result || busy || state.bot_thinking || animatingFx;
    undoBtn.disabled = blocked || !state.can_undo;
    resignBtn.disabled = blocked;
    flipBtn.disabled = !state;
  }

  /* ---------------- Tıklama ---------------- */
  function pieceColorOf(sq) {
    const p = state.squares[sq];
    return p ? p.c : null;
  }

  function canSelect(sq) {
    if (!state || state.result || busy || state.bot_thinking || animatingFx) return false;
    if (state.bill && state.bill.offer) return false;
    const piece = state.squares[sq];
    if (!piece) return false;
    if (piece.clone && mode !== "enhanced") return false;
    if (mode === "card") {
      const card = state.card;
      return card && card.drawn && card.remaining > 0 && card.mover === (piece.c === "w" ? "white" : "black");
    }
    if (mode === "classic" || mode === "mega" || mode === "enhanced") {
      return piece.c === (state.turn === "white" ? "w" : "b");
    }
    return state.human_color && piece.c === (state.human_color === "white" ? "w" : "b");
  }

  boardEl.addEventListener("click", function (event) {
    const cell = event.target.closest(".sq");
    if (!cell || !state) return;
    if (state.result || busy || state.bot_thinking || animatingFx) return;
    const sq = cell.dataset.sq;
    if (pendingAction) {
      handlePendingAction(sq);
      return;
    }
    if (state.bill && state.bill.offer) return;
    if (selected) {
      if (sq === selected) {
        selected = null;
        renderBoard();
        return;
      }
      const targets = state.legal[selected] || [];
      if (targets.indexOf(sq) >= 0) {
        attemptMove(selected, sq);
        return;
      }
    }
    if (canSelect(sq)) {
      selected = sq;
      sfx.click();
      renderBoard();
    } else if (selected) {
      selected = null;
      renderBoard();
    }
  });

  async function attemptMove(from, to) {
    if (busy || !state) return;
    const piece = state.squares[from];
    const size = state.size || 8;
    let promotion = "";
    if (piece && !piece.clone && piece.t === "p" && ((piece.c === "w" && to.slice(1) === String(size)) || (piece.c === "b" && to.slice(1) === "1"))) {
      promotion = await askPromotion(piece.c);
      if (!promotion) return;
    }
    const targetPiece = state.squares[to];
    busy = true;
    renderStatus();
    const prevHistory = (state.history || []).length;
    const res = await postJSON("/api/game/move", {
      game_id: state.id, from: from, to: to, promotion: promotion || "q",
    });
    busy = false;
    if (!res.ok) {
      toast(res.error || "Hamle yapılamadı.");
      render();
      return;
    }
    state = res.state;
    selected = null;
    if (targetPiece) sfx.capture();
    else sfx.move();
    if (state.check) sfx.check();
    if (state.bot_thinking && !thinkStart) thinkStart = Date.now();
    render();
    if (res.fx) playEnhancedFx(res.fx);
    if (state.bot_thinking) startPolling();
    else stopPolling();
  }

  /* ---------------- Kart ---------------- */
  async function drawCard() {
    if (busy || !state || state.result) return;
    const deck = document.getElementById("deck");
    if (deck) deck.classList.add("shuffling");
    sfx.card();
    busy = true;
    const res = await postJSON("/api/game/card/draw", { game_id: state.id });
    busy = false;
    if (!res.ok) {
      toast(res.error || "Kart çekilemedi.");
      render();
      return;
    }
    state = res.state;
    render();
    const drawn = document.getElementById("drawnCard");
    if (drawn) drawn.classList.add("flip");
    sfx.card();
  }

  /* ---------------- Modallar ---------------- */
  function openModal(html, closable) {
    dialog.innerHTML = (closable ? '<button class="dialog-close" type="button" aria-label="Kapat">✕</button>' : "") + html;
    modal.classList.add("open");
    if (closable) {
      const close = dialog.querySelector(".dialog-close");
      if (close) close.onclick = closeModal;
    }
  }
  function closeModal() {
    modal.classList.remove("open");
  }
  modal.addEventListener("click", function (event) {
    if (event.target === modal && dialog.querySelector(".dialog-close")) closeModal();
  });

  function askPromotion(color) {
    return new Promise(function (resolve) {
      const row = ["q", "r", "b", "n"].map(function (p) {
        return '<button type="button" data-p="' + p + '" title="' + NAME[p] + '">' + GLYPH[p] + "</button>";
      }).join("");
      openModal(
        "<h2>Terfi!</h2><p class=\"sub\">Piyon son sıraya ulaştı. Hangi taşa dönüşsün?</p>" +
        '<div class="promo-row">' + row + "</div>",
        false
      );
      dialog.querySelectorAll("[data-p]").forEach(function (btn) {
        btn.onclick = function () {
          closeModal();
          resolve(btn.dataset.p);
        };
      });
    });
  }

  /* ---------------- Bill teklifleri ---------------- */
  function pieceLabel(p) {
    if (!p) return "";
    return '<span class="piece ' + (p.c === "w" ? "w" : "b") + ' offer-piece">' + (GLYPH[p.t] || "") + "</span>";
  }

  function showBillOfferModal() {
    if (!state || !state.bill || !state.bill.offer || state.result) return;
    const offer = state.bill.offer;
    const key = offer.type + "|" + (offer.square || "");
    if (shownOfferKey === key) return;
    shownOfferKey = key;
    const sq = offer.square;
    const piece = sq ? state.squares[sq] : null;
    let body = "";
    if (offer.type === "steal_check") {
      body =
        '<div class="handshake-box bill-offer">' +
        '<div class="bill-eye">👁️</div>' +
        "<h2>Bill gözlerini kocaman açtı.</h2>" +
        '<p class="bill-voice">“Vay canına!!! Taşın çok güzel, dokunabilir miyim?”</p>' +
        (sq ? '<div class="offer-square"><span class="offer-sq-name">' + sq + "</span>" + pieceLabel(piece) + "</div>" : "") +
        '<div class="hands">🤝</div>' +
        '<div class="warn-line">El sıkışırsan o taş Bill’e geçer. Artık senin taşın olmaz.</div>' +
        "</div>" +
        '<div class="dialog-actions">' +
        '<button class="btn secondary" data-offer="no" type="button">Dokunma! ✋</button>' +
        '<button class="btn" data-offer="yes" type="button">El sıkış 🤝</button>' +
        "</div>";
    } else if (offer.type === "lightning") {
      body =
        '<div class="handshake-box bill-offer">' +
        '<div class="bill-eye">👁️</div>' +
        "<h2>Bill sırıtıyor.</h2>" +
        '<p class="bill-voice">“Haha çok tehlikeli duruyor değil mi, çok saldırgan bir taşım var orda değil mi?”</p>' +
        (sq ? '<div class="offer-square"><span class="offer-sq-name">' + sq + "</span>" + pieceLabel(piece) + "</div>" : "") +
        '<div class="hands">⚡</div>' +
        '<div class="warn-line">“Evet” dersen o taş yıldırım şarjı kazanır. Önüne taş alsan bile şahını delip geçer.</div>' +
        (offer.knight ? '<div class="warn-line">Ayrıca ilk şahı atla çekti: o at iki kez üst üste oynayabilir.</div>' : "") +
        "</div>" +
        '<div class="dialog-actions">' +
        '<button class="btn secondary" data-offer="no" type="button">Hayır! 🛡</button>' +
        '<button class="btn" data-offer="yes" type="button">(El sıkışıp) Evet kesinlikle 🤝</button>' +
        "</div>";
    } else if (offer.type === "no_moves") {
      body =
        '<div class="handshake-box bill-offer">' +
        '<div class="bill-eye">👁️</div>' +
        "<h2>Bill köşeye sıkıştı.</h2>" +
        '<p class="bill-voice">“Oldukça kötü durumdayım, bana biraz şans tanır mısın?”</p>' +
        '<div class="hands">🤝</div>' +
        '<div class="warn-line">El sıkışırsan bütün taşlarının rengi tersine döner ve Bill’in olur.</div>' +
        "</div>" +
        '<div class="dialog-actions">' +
        '<button class="btn secondary" data-offer="no" type="button">İstemiyorum, kazandım! 🏆</button>' +
        '<button class="btn" data-offer="yes" type="button">(El sıkışıp) Evet 🤝</button>' +
        "</div>";
    } else if (offer.type === "draw") {
      body =
        '<div class="handshake-box bill-offer">' +
        '<div class="bill-eye">👁️</div>' +
        "<h2>Bill elini uzatıyor.</h2>" +
        '<p class="bill-voice">“Berabere. El sıkışalım mı? Söz, bir şey yapmayacağım. Ben bir beyefendiyim. Üçgen bir beyefendi.”</p>' +
        '<div class="hands">🤝</div>' +
        '<div class="warn-line">Uyarı: El sıkışırsan taşlarının rengini değiştirir; hepsi Bill’in olur. Reddedersen berabere biter.</div>' +
        "</div>" +
        '<div class="dialog-actions">' +
        '<button class="btn secondary" data-offer="no" type="button">Reddet</button>' +
        '<button class="btn" data-offer="yes" type="button">El sıkış 🤝</button>' +
        "</div>";
    }
    if (!body) return;
    openModal(body, false);
    dialog.querySelectorAll("[data-offer]").forEach(function (btn) {
      btn.onclick = function () { sendOffer(btn.dataset.offer === "yes"); };
    });
  }

  async function sendOffer(accept) {
    if (!state || !state.bill || !state.bill.offer) return;
    const gameId = state.id;
    const kind = state.bill.offer.type;
    closeModal();
    if (accept && (kind === "steal_check" || kind === "lightning" || kind === "no_moves" || kind === "draw")) {
      glitchTitle(kind === "no_moves" ? "RENKLER YENİDEN YAZILIYOR" : "GERÇEKLİK YENİDEN YAZILIYOR");
      sfx.bill();
      await new Promise(function (r) { setTimeout(r, 650); });
    }
    const res = await postJSON("/api/game/bill/handshake", { game_id: gameId, accept: accept });
    shownOfferKey = null;
    if (!res.ok) {
      toast(res.error || "Bill cevap vermedi.");
      return;
    }
    state = res.state;
    selected = null;
    if (state.bot_thinking) {
      thinkStart = Date.now();
      startPolling();
    } else {
      stopPolling();
    }
    render();
  }

  /* ---------------- Bill olayları / animasyonlar ---------------- */
  function handleBillEvents(prevId) {
    if (!state || !state.bill) return;
    const events = state.bill.events || [];
    events.forEach(function (ev) {
      if ((ev.id || 0) <= prevId || (ev.id || 0) <= lastEventId) return;
      lastEventId = Math.max(lastEventId, ev.id || 0);
      if (ev.type === "steal") animateSteal(ev.square);
      else if (ev.type === "lightning") animateLightning(ev.square);
      else if (ev.type === "colorflip") animateColorFlip();
      else if (ev.type === "stolen_king") animateStolenKing(ev.square);
      else if (ev.type === "offer_declined") toast("Bill omuz silkti: “Pekâlâ. Kurallar hâlâ benim.”");
    });
  }

  function cellRect(sq) {
    const cell = boardEl.querySelector('[data-sq="' + sq + '"]');
    if (!cell) return null;
    const pieceEl = cell.querySelector(".piece");
    const node = pieceEl || cell;
    return { rect: node.getBoundingClientRect(), cell: cell, pieceEl: pieceEl };
  }

  function animateSteal(sq) {
    const info = sq ? cellRect(sq) : null;
    if (!info) return;
    const { cell } = info;
    const crect = cell.getBoundingClientRect();
    const cx = crect.left + crect.width / 2;
    const cy = crect.top + crect.height / 2;
    glitchTitle("TAŞ EL DEĞİŞTİRDİ");
    sfx.bill();
    const ring = el("div", "morph-ring");
    ring.style.left = cx + "px";
    ring.style.top = cy + "px";
    ring.style.width = ring.style.height = Math.max(crect.width, crect.height) * 1.75 + "px";
    document.body.appendChild(ring);
    setTimeout(function () { ring.remove(); }, 1800);
    const glow = el("div", "morph-glow");
    glow.style.left = crect.left + "px";
    glow.style.top = crect.top + "px";
    glow.style.width = crect.width + "px";
    glow.style.height = crect.height + "px";
    const rect = crect;
    document.body.appendChild(glow);
    setTimeout(function () { glow.remove(); }, 1900);
    cell.classList.add("steal-flash");
    spawnParticles(rect.left + rect.width / 2, rect.top + rect.height / 2, 46, ["#ffe66d", "#ffb347", "#ffffff", "#a68cff", "#63e6ff"]);
    setTimeout(function () {
      const fresh = boardEl.querySelector('[data-sq="' + sq + '"] .piece');
      if (fresh) fresh.classList.add("morph-in");
    }, 650);
  }

  function animateLightning(sq) {
    const info = sq ? cellRect(sq) : null;
    if (!info) return;
    const { rect, cell } = info;
    glitchTitle("YILDIRIM ŞARJI");
    sfx.bill();
    const bolt = el("div", "lightning-bolt", "⚡");
    bolt.style.left = (rect.left + rect.width / 2) + "px";
    bolt.style.top = (rect.top + rect.height / 2) + "px";
    bolt.style.fontSize = rect.height * 1.9 + "px";
    document.body.appendChild(bolt);
    setTimeout(function () { bolt.remove(); }, 1500);
    for (let i = 0; i < 5; i++) {
      setTimeout(function () { spawnSparks(rect.left + rect.width / 2, rect.top + rect.height / 2, 10); }, i * 110);
    }
    cell.classList.add("charged");
    boardShell.classList.add("zap");
    setTimeout(function () { boardShell.classList.remove("zap"); }, 700);
  }

  function spawnSparks(x, y, count) {
    for (let i = 0; i < count; i++) {
      const p = el("div", "spark");
      const angle = Math.random() * Math.PI * 2;
      const len = 14 + Math.random() * 46;
      p.style.left = x + "px";
      p.style.top = y + "px";
      p.style.width = len + "px";
      p.style.transform = "rotate(" + (angle * 180 / Math.PI) + "deg)";
      document.body.appendChild(p);
      setTimeout(function () {
        p.style.opacity = "0";
        p.style.transform = "rotate(" + (angle * 180 / Math.PI) + "deg) translateX(" + (20 + Math.random() * 30) + "px)";
      }, 30);
      setTimeout(function () { p.remove(); }, 620);
    }
  }

  function animateColorFlip() {
    glitchTitle("RENKLER TERSİNE DÖNDÜ");
    sfx.bill();
    const pieces = boardEl.querySelectorAll(".piece");
    pieces.forEach(function (node, i) {
      setTimeout(function () { node.classList.add("flip-morph"); }, i * 10);
    });
    const rect = boardEl.getBoundingClientRect();
    spawnParticles(rect.left + rect.width / 2, rect.top + rect.height / 2, 90, ["#ffe66d", "#ffb347", "#ffffff", "#a68cff"]);
  }

  function animateStolenKing(sq) {
    const info = sq ? cellRect(sq) : null;
    if (!info) return;
    const rect = info.rect;
    spawnParticles(rect.left + rect.width / 2, rect.top + rect.height / 2, 30, ["#ffe66d", "#ffb347", "#ffffff"]);
  }

  /* ---------------- Hareketsizlik uyarısı (bot maçları) ---------------- */
  function updateInactiveBanner() {
    if (!inactiveWarnEl) return;
    if (!inactiveDeadline || (state && state.result)) {
      inactiveWarnEl.hidden = true;
      return;
    }
    const now = Date.now() / 1000;
    const left = Math.max(0, Math.ceil(inactiveDeadline - now));
    if (now >= inactiveWarnAt) {
      const m = Math.floor(left / 60);
      const sec = left % 60;
      inactiveWarnEl.hidden = false;
      inactiveWarnEl.innerHTML = "⚠ Bu maç <b>" + m + " dk " + String(sec).padStart(2, "0") +
        " sn</b> içinde kapatılacak. Devam etmek için bir hamle yap.";
      if (!inactiveWarned) {
        inactiveWarned = true;
        toast("Dikkat: bu bot maçı 10 dakika içinde kapatılacak.");
        sfx.check();
      }
    } else {
      inactiveWarnEl.hidden = true;
    }
  }

  async function checkInactiveClosed() {
    if (!state || inactiveClosing) return;
    inactiveClosing = true;
    try {
      const r = await fetch("/api/game/state?game_id=" + encodeURIComponent(state.id));
      const res = await r.json();
      if (res && res.ok && res.state) {
        state = res.state;
        render();
      }
    } catch (err) { /* yoksay */ }
    inactiveClosing = false;
  }

  function inactiveTick() {
    if (!state || !inactiveDeadline) return;
    updateInactiveBanner();
    if (Date.now() / 1000 >= inactiveDeadline) checkInactiveClosed();
  }

  function syncInactivity() {
    const info = state && !state.result ? state.inactive : null;
    if (!info) {
      inactiveKey = "";
      inactiveDeadline = 0;
      inactiveWarnAt = 0;
      inactiveWarned = false;
      if (inactiveWarnEl) inactiveWarnEl.hidden = true;
      return;
    }
    const key = info.close_at + ":" + info.server_time;
    if (key !== inactiveKey) {
      inactiveKey = key;
      const now = Date.now() / 1000;
      // Sunucu saatine göre kalan süreyi tarayıcı saatine çevir.
      inactiveWarnAt = now + (info.warn_at - info.server_time);
      inactiveDeadline = now + (info.close_at - info.server_time);
      inactiveWarned = false;
    }
    updateInactiveBanner();
    if (!inactiveTimer) inactiveTimer = setInterval(inactiveTick, 1000);
  }

  /* ---------------- Sonuç ---------------- */
  function maybeShowResult() {
    if (!state || !state.result) return;
    if (state.bill && state.bill.offer && !state.result.pending) {
      // check teklifleri oyun bitmeden gelir; onlar render sırasında gösterilir
    }
    if (state.result.pending || (state.bill && state.bill.offer && state.bill.offer.type === "draw")) {
      const key = "handshake|" + state.result.moves;
      if (resultShownFor === key) return;
      resultShownFor = key;
      setTimeout(showBillOfferModal, 450);
      return;
    }
    const key = state.result.title + "|" + state.result.effect + "|" + state.result.moves;
    if (resultShownFor === key) return;
    resultShownFor = key;
    setTimeout(function () { playEnding(state.result); }, 350);
  }

  function drawKindFor(result) {
    if (result.draw_kind) return result.draw_kind;
    const map = { stalemate: "stalemate", material: "material", fivefold: "fivefold", seventyfive: "seventyfive", fifty: "seventyfive" };
    return map[result.reason_key] || null;
  }

  function playEnding(result) {
    if (result.reason_key === "deus_vult" && (result.winner === "white" || result.winner === "black")) {
      goldenVictory(result.winner === "white" ? "w" : "b");
    }
    const drawKind = (result.outcome === "draw" || result.winner === "draw") ? drawKindFor(result) : null;
    if (drawKind) animateDraw(drawKind);
    const delay = result.effect === "bill_defeated" ? 2500 : result.effect === "king_stone" ? 2100
      : result.effect === "cheat_mate" ? 1000 : result.effect === "color_flip" ? 1500
      : result.effect === "lightning_mate" ? 1300
      : drawKind ? 2600 : 600;
    if (result.effect === "bill_defeated") { sfx.bill(); shatterBoard(); }
    else if (result.effect === "king_stone") { sfx.bill(); stoneKing(); }
    else if (result.effect === "cheat_mate") { boardShell.classList.add("shake"); sfx.bill(); }
    else if (result.effect === "lightning_mate") { boardShell.classList.add("zap"); sfx.bill(); }
    else if (result.effect === "color_flip") { sfx.bill(); }
    else if (result.outcome === "win") sfx.win();
    else if (result.outcome === "loss") sfx.lose();
    setTimeout(function () {
      if (result.graduation) starBurst();
      if (result.effect === "bill_defeated" && state.bill) showRematchModal(result);
      else showResultModal(result);
    }, delay);
  }

  function showRematchModal(result) {
    rematchPending = false;
    let html =
      '<div class="handshake-box rematch-box">' +
      '<div class="bill-eye">👁️</div>' +
      "<h2>Bill Cipher yenildi!</h2>" +
      '<p class="sub">' + result.reason + "</p>" +
      '<p class="bill-voice">“Off neyse moralimi seni yenebileceğim bir maç düzeltir ama biraz bana şans tanır mısın?”</p>' +
      '<div class="reveal"><span>Bill Cipher’ın gizli ELO’su</span><b>' + result.bill_elo + "</b></div>" +
      '<div class="warn-line">El sıkışırsan rövanşta Bill’in piyon ve şah hariç bütün taşları vezir olur.</div>' +
      "</div>" +
      '<div class="dialog-actions rematch-actions">' +
      '<button class="btn secondary" data-rm="no" type="button">İstemiyorum</button>' +
      '<button class="btn secondary" data-rm="plain" type="button">(El sıkışmadan) evet oynayalım</button>' +
      '<button class="btn" data-rm="handshake" type="button">(El sıkışıp) evet oynayalım 🤝</button>' +
      "</div>";
    openModal(html, false);
    dialog.querySelectorAll("[data-rm]").forEach(function (btn) {
      btn.onclick = function () { sendRematch(btn.dataset.rm); };
    });
  }

  async function sendRematch(choice) {
    if (rematchPending || !state) return;
    const gameId = state.id;
    if (choice === "no") {
      closeModal();
      if (state.result) showResultModal(state.result);
      return;
    }
    rematchPending = true;
    closeModal();
    if (choice === "handshake") {
      glitchTitle("BİLL'İN TAŞLARI VEZİRE DÖNÜŞÜYOR");
      sfx.bill();
      await new Promise(function (r) { setTimeout(r, 800); });
    }
    const res = await postJSON("/api/game/bill/rematch", { game_id: gameId, choice: choice });
    rematchPending = false;
    if (!res.ok) {
      toast(res.error || "Rövanş başlatılamadı.");
      return;
    }
    if (!res.state) return;
    adoptState(res.state, true);
    if (choice === "handshake") {
      toast("Rövanş başladı: Bill’in bütün ağır taşları vezir oldu. İyi şanslar…");
    } else {
      toast("Rövanş başladı. Bu sefer el sıkışmadın.");
    }
  }

  function showResultModal(result) {
    const icon = result.outcome === "win" || result.outcome === "white_win" || result.outcome === "black_win" ? "🏆" : result.outcome === "loss" ? "💀" : result.outcome === "draw" ? "🤝" : "♟";
    let html = '<div class="result-icon">' + icon + "</div>" +
      "<h2>" + result.title + "</h2>" +
      '<p class="sub">' + result.reason + "</p>" +
      "<p>" + result.text + "</p>" +
      '<div class="result-stats">' +
      "<div><span>Mod</span><b>" + (MODE_TITLES[mode] || "Satranç") + "</b></div>" +
      "<div><span>Hamle</span><b>" + result.moves + "</b></div>" +
      (mode === "learn" ? "<div><span>Seviye</span><b>" + state.level + " ELO</b></div>" : "") +
      (state.opponent && state.opponent.elo ? "<div><span>Rakip</span><b>" + state.opponent.elo + " ELO</b></div>" : "") +
      "</div>";
    if (result.bill_elo) {
      html += '<div class="reveal"><span>Bill Cipher’ın gizli ELO’su</span><b>' + result.bill_elo + "</b></div>";
    }
    if (result.graduation) {
      html += '<div class="graduate">🎓 Mezun oldun! Artık pratikler ve deneyimle gelişebilirsin.</div>';
    }
    if (mode === "learn" || mode === "bot" || mode === "classic") {
      html += '<div class="review-box" id="reviewBox">' + reviewHtml(state.review) + "</div>";
    }
    html += '<div class="dialog-actions"><button class="btn secondary" data-action="menu" type="button">Menüye dön</button>' +
      '<button class="btn" data-action="again" type="button">Tekrar oyna</button></div>';
    reviewPly = -1;
    openModal(html, true);
    dialog.querySelector('[data-action="menu"]').onclick = function () { location.href = "/"; };
    dialog.querySelector('[data-action="again"]').onclick = function () { location.reload(); };
    wireReviewBox();
    startReviewPolling();
  }

  /* ---------------- Stockfish maç sonu analizi ---------------- */
  let reviewTimer = null;
  let reviewPly = -1;
  const START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

  function renderFenBoard(box, fen, last) {
    const placement = (fen || START_FEN).split(" ")[0];
    const rows = placement.split("/");
    const map = {};
    rows.forEach(function (row, r) {
      let file = 0;
      for (let i = 0; i < row.length; i++) {
        const ch = row[i];
        if (ch >= "1" && ch <= "8") { file += Number(ch); continue; }
        const color = ch === ch.toUpperCase() ? "w" : "b";
        map[FILES8[file] + (8 - r)] = { t: ch.toLowerCase(), c: color };
        file += 1;
      }
    });
    const flip = orientation === "black";
    const files = flip ? FILES8.slice().reverse() : FILES8;
    let html = "";
    for (let r = 0; r < 8; r++) {
      for (let f = 0; f < 8; f++) {
        const file = files[f];
        const rank = flip ? r + 1 : 8 - r;
        const sq = file + rank;
        const p = map[sq];
        const light = (file.charCodeAt(0) - 96 + rank) % 2 === 1;
        html += '<div class="rv-sq ' + (light ? "light" : "dark") + (last.indexOf(sq) >= 0 ? " last" : "") + '">' +
          (p ? '<span class="rv-piece ' + p.c + '">' + (GLYPH[p.t] || "?") + "</span>" : "") + "</div>";
      }
    }
    box.innerHTML = html;
  }

  function renderReviewSelection(scroll) {
    const rev = state && state.review;
    if (!rev || rev.status !== "ready") return;
    const moves = rev.moves || [];
    if (reviewPly < -1) reviewPly = -1;
    if (reviewPly >= moves.length) reviewPly = moves.length - 1;
    const boardBox = document.getElementById("rvBoard");
    if (!boardBox) return;
    const cur = reviewPly >= 0 ? moves[reviewPly] : null;
    let fen = rev.start_fen || START_FEN;
    if (cur) {
      if (cur.fen) fen = cur.fen;
      else {
        for (let i = reviewPly; i >= 0; i--) { if (moves[i].fen) { fen = moves[i].fen; break; } }
      }
    }
    const last = cur && cur.uci ? [cur.uci.slice(0, 2), cur.uci.slice(2, 4)] : [];
    renderFenBoard(boardBox, fen, last);
    const title = document.getElementById("rvViewTitle");
    if (title) title.textContent = cur ? (cur.n + ". hamle · " + cur.san + " (" + (cur.color === "white" ? "Beyaz" : "Siyah") + ")") : "Başlangıç pozisyonu";
    const ev = document.getElementById("rvViewEval");
    if (ev) ev.textContent = cur && typeof cur.eval === "number" ? ("Değerlendirme: " + (cur.eval > 0 ? "+" : "") + cur.eval.toFixed(2)) : "";
    const text = document.getElementById("rvViewText");
    if (text) text.textContent = cur ? (cur.label + " " + cur.text) : "Bir hamleye tıkla; tahta o hamleden sonraki pozisyonu gösterir.";
    Array.from(document.querySelectorAll("#reviewBox .review-move")).forEach(function (row) {
      const on = Number(row.dataset.ply) === reviewPly;
      row.classList.toggle("sel", on);
      if (on && scroll) row.scrollIntoView({ block: "nearest" });
    });
    document.querySelectorAll("#reviewBox [data-rv-nav]").forEach(function (btn) {
      const act = btn.dataset.rvNav;
      btn.disabled = (act === "start" || act === "prev") ? reviewPly <= -1 : reviewPly >= moves.length - 1;
    });
  }

  function wireReviewBox() {
    const box = document.getElementById("reviewBox");
    if (!box) return;
    if (box.dataset.wired !== "1") {
      box.dataset.wired = "1";
      box.addEventListener("click", function (event) {
        const row = event.target.closest(".review-move");
        if (row && row.dataset.ply !== undefined) {
          reviewPly = Number(row.dataset.ply);
          renderReviewSelection(true);
          return;
        }
        const nav = event.target.closest("[data-rv-nav]");
        if (!nav || nav.disabled) return;
        const rev = state && state.review;
        const moves = (rev && rev.moves) || [];
        const act = nav.dataset.rvNav;
        if (act === "start") reviewPly = -1;
        else if (act === "prev") reviewPly = Math.max(-1, reviewPly - 1);
        else if (act === "next") reviewPly = Math.min(moves.length - 1, reviewPly + 1);
        else if (act === "end") reviewPly = moves.length - 1;
        renderReviewSelection(true);
      });
    }
    renderReviewSelection(false);
  }

  function reviewLabelKey(label) {
    return { "!!": "brilliant", "!": "great", "★": "best", "✓": "good", "!?": "interesting", "?!": "inaccuracy", "?": "mistake", "??": "blunder" }[label] || "good";
  }

  function reviewSummaryHtml(summary) {
    if (!summary) return "";
    const parts = [
      ["brilliant", "!! Parlak"], ["great", "! Göz alıcı"], ["best", "★ En iyi"], ["good", "✓ İyi"],
      ["interesting", "!? İlginç"], ["inaccuracy", "?! Şüpheli"], ["mistake", "? Hata"], ["blunder", "?? Vahim"],
    ];
    function row(color, title) {
      const s = summary[color] || {};
      return '<div class="rv-sum-row"><b class="' + (color === "white" ? "w" : "b") + '">' + title + "</b>" +
        parts.filter(function (p) { return s[p[0]]; }).map(function (p) {
          return '<span class="rv-sum l-' + p[0] + '">' + p[1] + " ×" + s[p[0]] + "</span>";
        }).join("") + "</div>";
    }
    return '<div class="rv-summary">' + row("white", "Beyaz") + row("black", "Siyah") + "</div>";
  }

  function reviewHtml(rev) {
    if (!rev) return "";
    if (rev.status === "running") {
      return '<div class="review-head"><b>🔍 Stockfish analizi</b><span>Hamleler tek tek değerlendiriliyor…</span></div>' +
        '<div class="review-loading"><i></i><i></i><i></i></div>';
    }
    if (rev.status === "unavailable") {
      return '<div class="review-head"><b>🔍 Stockfish analizi</b><span>Stockfish şu an kullanılamıyor; analiz yapılamadı.</span></div>';
    }
    const moves = rev.moves || [];
    if (!moves.length) return "";
    const rows = moves.map(function (m, i) {
      const ev = typeof m.eval === "number" ? (m.eval > 0 ? "+" : "") + m.eval.toFixed(2) : "";
      return '<div class="review-move ' + m.color + '" data-ply="' + i + '" role="button" tabindex="0" title="Pozisyonu gör">' +
        '<span class="rv-n">' + m.n + ".</span>" +
        '<span class="rv-sym ' + (m.color === "white" ? "w" : "b") + '">' + (m.color === "white" ? "♔" : "♚") + "</span>" +
        '<span class="rv-san">' + m.san + "</span>" +
        '<span class="rv-label l-' + reviewLabelKey(m.label) + '" title="' + m.text + '">' + m.label + "</span>" +
        '<span class="rv-text">' + m.text + "</span>" +
        '<span class="rv-eval">' + ev + "</span></div>";
    }).join("");
    return '<div class="review-head"><b>🔍 Stockfish analizi</b><span>Her hamle tekrar değerlendirildi · hamleye tıkla, pozisyonu gör</span></div>' +
      '<div class="rv-viewer">' +
        '<div class="rv-board" id="rvBoard"></div>' +
        '<div class="rv-info">' +
          '<div class="rv-view-title" id="rvViewTitle">Başlangıç pozisyonu</div>' +
          '<div class="rv-view-eval" id="rvViewEval"></div>' +
          '<div class="rv-view-text" id="rvViewText">Bir hamleye tıkla; tahta o hamleden sonraki pozisyonu gösterir.</div>' +
          '<div class="rv-nav">' +
            '<button class="btn tiny secondary" type="button" data-rv-nav="start">⏮ Başlangıç</button>' +
            '<button class="btn tiny secondary" type="button" data-rv-nav="prev">◀ Geri</button>' +
            '<button class="btn tiny secondary" type="button" data-rv-nav="next">İleri ▶</button>' +
            '<button class="btn tiny secondary" type="button" data-rv-nav="end">Son ⏭</button>' +
          "</div>" +
        "</div>" +
      "</div>" +
      reviewSummaryHtml(rev.summary) +
      '<div class="review-legend"><span>?? Vahim hata</span><span>? Hata</span><span>?! Şüpheli</span><span>!? İlginç</span><span>! Göz alıcı</span><span>!! Parlak</span><span>★ En iyi</span></div>' +
      '<div class="review-list">' + rows + "</div>";
  }

  function startReviewPolling() {
    if (reviewTimer) clearInterval(reviewTimer);
    reviewTimer = null;
    if (!state || !state.review || state.review.status !== "running") return;
    reviewTimer = setInterval(async function () {
      if (!state || !state.review || state.review.status !== "running") {
        clearInterval(reviewTimer);
        reviewTimer = null;
        return;
      }
      try {
        const r = await fetch("/api/game/review?game_id=" + encodeURIComponent(state.id));
        const res = await r.json();
        if (res && res.ok && res.review) {
          state.review = res.review;
          const box = document.getElementById("reviewBox");
          if (box) {
            box.innerHTML = reviewHtml(res.review);
            wireReviewBox();
          }
          if (state.review.status !== "running") {
            clearInterval(reviewTimer);
            reviewTimer = null;
          }
        }
      } catch (err) { /* yoksay */ }
    }, 1200);
  }

  /* ---------------- Beraberlik animasyonları ---------------- */
  function drawCellOf(colorKey) {
    let found = null;
    Object.keys(state.squares).forEach(function (sq) {
      const p = state.squares[sq];
      if (p.t === "k" && p.c === colorKey) found = sq;
    });
    if (!found) return null;
    return boardEl.querySelector('[data-sq="' + found + '"]');
  }

  function floatOnCell(cell, cls, html) {
    if (!cell) return;
    const r = cell.getBoundingClientRect();
    const node = el("div", "draw-fx " + cls, html);
    node.style.left = (r.left + r.width / 2) + "px";
    node.style.top = (r.top + r.height / 2) + "px";
    node.style.fontSize = r.height * 0.95 + "px";
    document.body.appendChild(node);
    setTimeout(function () { node.remove(); }, 3400);
  }

  const SWORD_DEFS =
    '<defs>' +
      '<linearGradient id="swBlade" x1="0" y1="0" x2="1" y2="0">' +
        '<stop offset="0" stop-color="#ffffff"/><stop offset=".42" stop-color="#d7e8f8"/>' +
        '<stop offset=".58" stop-color="#8ea6bf"/><stop offset="1" stop-color="#eaf5ff"/>' +
      '</linearGradient>' +
      '<linearGradient id="swGold" x1="0" y1="0" x2="0" y2="1">' +
        '<stop offset="0" stop-color="#fff3c4"/><stop offset=".5" stop-color="#e0ae36"/><stop offset="1" stop-color="#8b6213"/>' +
      '</linearGradient>' +
      '<linearGradient id="swGrip" x1="0" y1="0" x2="1" y2="0">' +
        '<stop offset="0" stop-color="#5a3416"/><stop offset=".5" stop-color="#a0612e"/><stop offset="1" stop-color="#4a2a10"/>' +
      '</linearGradient>' +
    '</defs>';
  const SWORD_WHOLE =
    '<svg class="sword-svg sword-whole" viewBox="0 0 80 200" aria-hidden="true">' + SWORD_DEFS +
      '<path d="M40 5 L56 30 L52 132 L28 132 L24 30 Z" fill="url(#swBlade)" stroke="#f2fbff" stroke-width="1.4"/>' +
      '<path d="M40 10 L43.4 35 L43.4 127 L36.6 127 L36.6 35 Z" fill="#ffffff" opacity=".55"/>' +
      '<rect x="11" y="131" width="58" height="11" rx="5.5" fill="url(#swGold)" stroke="#6e4a0c" stroke-width="1.2"/>' +
      '<rect x="34" y="142" width="12" height="38" rx="4" fill="url(#swGrip)" stroke="#2b1707" stroke-width="1"/>' +
      '<path d="M34 152 H46 M34 161 H46 M34 170 H46" stroke="#2b1707" stroke-width="1.8" opacity=".7"/>' +
      '<circle cx="40" cy="186" r="9" fill="url(#swGold)" stroke="#6e4a0c" stroke-width="1.2"/>' +
    '</svg>';
  const SWORD_TOP =
    '<svg class="sword-svg sword-top" viewBox="0 0 80 200" aria-hidden="true">' + SWORD_DEFS +
      '<path d="M40 5 L56 30 L52 98 L46 92 L40 100 L34 93 L28 98 L24 30 Z" fill="url(#swBlade)" stroke="#f2fbff" stroke-width="1.4"/>' +
      '<path d="M40 10 L43.4 35 L43.4 91 L36.6 91 L36.6 35 Z" fill="#ffffff" opacity=".55"/>' +
    '</svg>';
  const SWORD_BOTTOM =
    '<svg class="sword-svg sword-bottom" viewBox="0 0 80 200" aria-hidden="true">' + SWORD_DEFS +
      '<path d="M28 97 L34 92 L40 99 L46 91 L52 96 L52 132 L28 132 Z" fill="url(#swBlade)" stroke="#f2fbff" stroke-width="1.4"/>' +
      '<rect x="11" y="131" width="58" height="11" rx="5.5" fill="url(#swGold)" stroke="#6e4a0c" stroke-width="1.2"/>' +
      '<rect x="34" y="142" width="12" height="38" rx="4" fill="url(#swGrip)" stroke="#2b1707" stroke-width="1"/>' +
      '<path d="M34 152 H46 M34 161 H46 M34 170 H46" stroke="#2b1707" stroke-width="1.8" opacity=".7"/>' +
      '<circle cx="40" cy="186" r="9" fill="url(#swGold)" stroke="#6e4a0c" stroke-width="1.2"/>' +
    '</svg>';

  function animateDraw(kind) {
    const wKing = drawCellOf("w");
    const bKing = drawCellOf("b");
    if (kind === "stalemate") {
      const turnColor = state.turn === "white" ? "w" : "b";
      const stalemated = turnColor === "w" ? wKing : bKing;
      const stalemating = turnColor === "w" ? bKing : wKing;
      glitchTitle("PAT!");
      floatOnCell(stalemated, "fx-book", '<span class="book-cover">C</span>');
      floatOnCell(stalemating, "fx-sword",
        '<div class="sword-rig">' + SWORD_WHOLE +
        '<div class="sword-broken">' + SWORD_TOP + SWORD_BOTTOM + '</div>' +
        '<span class="sword-flash"></span>' +
        '<i class="sword-spark sp1"></i><i class="sword-spark sp2"></i><i class="sword-spark sp3"></i><i class="sword-spark sp4"></i><i class="sword-spark sp5"></i><i class="sword-spark sp6"></i>' +
        '</div>');
    } else if (kind === "material") {
      glitchTitle("YETERSİZ MATERYAL");
      const doc = '<div class="fx-doc"><span class="doc-line"></span><span class="doc-line short"></span><span class="quill">🖋️</span></div>';
      floatOnCell(wKing, "fx-doc-wrap", doc);
      floatOnCell(bKing, "fx-doc-wrap", doc);
      Object.keys(state.squares).forEach(function (sq) {
        const p = state.squares[sq];
        if (p.t === "k") return;
        const cell = boardEl.querySelector('[data-sq="' + sq + '"]');
        if (!cell) return;
        const r = cell.getBoundingClientRect();
        const node = el("div", "draw-fx fx-sheath", "🗡️");
        node.style.left = (r.left + r.width / 2) + "px";
        node.style.top = (r.top + r.height / 2) + "px";
        node.style.fontSize = r.height * 0.7 + "px";
        document.body.appendChild(node);
        setTimeout(function () { node.remove(); }, 3400);
      });
    } else if (kind === "fivefold") {
      glitchTitle("5 KEZ TEKRAR");
      floatOnCell(wKing, "fx-qmark", "?");
      floatOnCell(bKing, "fx-qmark", "?");
    } else if (kind === "seventyfive") {
      glitchTitle("75 HAMLE KURALI");
      floatOnCell(wKing, "fx-bang", "!?");
      floatOnCell(bKing, "fx-bang", "!?");
    }
  }

  /* ---------------- Animasyonlar ---------------- */
  function glitchTitle(text) {
    const node = el("div", "glitch-title", text);
    document.body.appendChild(node);
    setTimeout(function () { node.remove(); }, 2500);
  }

  function spawnParticles(x, y, count, palette) {
    for (let i = 0; i < count; i++) {
      const p = el("div", "particle");
      const color = palette[Math.floor(Math.random() * palette.length)];
      p.style.left = x + "px";
      p.style.top = y + "px";
      p.style.background = color;
      p.style.boxShadow = "0 0 12px " + color;
      const size = 2 + Math.random() * 5;
      p.style.width = size + "px";
      p.style.height = size + "px";
      p.style.transition = "transform 1.2s cubic-bezier(.2,.7,.3,1), opacity 1.2s";
      document.body.appendChild(p);
      const angle = Math.random() * Math.PI * 2;
      const dist = 60 + Math.random() * 320;
      requestAnimationFrame(function () {
        requestAnimationFrame(function () {
          p.style.transform = "translate(" + Math.cos(angle) * dist + "px," + Math.sin(angle) * dist + "px) scale(.3)";
          p.style.opacity = "0";
        });
      });
      setTimeout(function () { p.remove(); }, 1400);
    }
  }

  function shatterBoard() {
    const rect = boardEl.getBoundingClientRect();
    const size = rect.width / 8;
    const wrap = el("div", "shatter");
    wrap.style.left = rect.left + "px";
    wrap.style.top = rect.top + "px";
    wrap.style.width = rect.width + "px";
    wrap.style.height = rect.height + "px";
    const cells = Array.from(boardEl.children);
    cells.forEach(function (cell, i) {
      const frag = cell.cloneNode(true);
      frag.classList.add("frag");
      frag.querySelectorAll(".dot, .coord").forEach(function (n) { n.remove(); });
      frag.style.left = (i % 8) * size + "px";
      frag.style.top = Math.floor(i / 8) * size + "px";
      frag.style.width = size + "px";
      frag.style.height = size + "px";
      frag.style.fontSize = size * 0.8 + "px";
      wrap.appendChild(frag);
    });
    document.body.appendChild(wrap);
    boardEl.style.opacity = "0.05";
    boardShell.classList.add("shake");
    void wrap.getBoundingClientRect();
    requestAnimationFrame(function () {
      Array.from(wrap.children).forEach(function (frag) {
        const angle = Math.random() * Math.PI * 2;
        const dist = 140 + Math.random() * 420;
        const dx = Math.cos(angle) * dist;
        const dy = Math.sin(angle) * dist - 90;
        const rot = (Math.random() - 0.5) * 280;
        frag.style.transform = "translate(" + dx + "px," + dy + "px) rotate(" + rot + "deg) scale(" + (0.4 + Math.random() * 0.9) + ")";
        frag.style.opacity = "0";
      });
    });
    spawnParticles(rect.left + rect.width / 2, rect.top + rect.height / 2, 70, ["#63e6ff", "#a68cff", "#ff7ad9", "#ffffff"]);
    glitchTitle("MOLEKÜLLER AYRILDI");
    setTimeout(function () {
      wrap.remove();
      boardEl.style.opacity = "1";
      boardShell.classList.remove("shake");
    }, 2500);
  }

  function stoneKing() {
    const human = state.human_color || "white";
    const kingColor = human === "white" ? "w" : "b";
    let kingSq = null;
    Object.keys(state.squares).forEach(function (sq) {
      const p = state.squares[sq];
      if (p.t === "k" && p.c === kingColor) kingSq = sq;
    });
    if (!kingSq) return;
    const cell = boardEl.querySelector('[data-sq="' + kingSq + '"]');
    const pieceEl = cell ? cell.querySelector(".piece") : null;
    if (!pieceEl) return;
    const rect = pieceEl.getBoundingClientRect();
    const target = sidePanel.querySelector(".pocket") || sidePanel.querySelector(".panel-head .avatar") || sidePanel;
    const targetRect = target.getBoundingClientRect();
    const clone = el("div", "fly-king", "♚");
    clone.style.left = rect.left + "px";
    clone.style.top = rect.top + "px";
    clone.style.fontSize = rect.height + "px";
    clone.style.color = "#aab4c4";
    clone.style.textShadow = "0 2px 0 #5b6472, 0 0 18px rgba(200,220,255,.35)";
    document.body.appendChild(clone);
    pieceEl.style.opacity = "0";
    spawnParticles(rect.left + rect.width / 2, rect.top + rect.height / 2, 26, ["#cfd8e6", "#8b97a8", "#ffffff"]);
    void clone.getBoundingClientRect();
    requestAnimationFrame(function () {
      const dx = targetRect.left + targetRect.width / 2 - (rect.left + rect.width / 2);
      const dy = targetRect.top + targetRect.height / 2 - (rect.top + rect.height / 2);
      clone.style.transform = "translate(" + dx + "px," + dy + "px) scale(.35) rotate(24deg)";
      clone.style.opacity = "0";
    });
    setTimeout(function () { clone.remove(); }, 1700);
  }

  function starBurst() {
    spawnParticles(window.innerWidth / 2, window.innerHeight * 0.34, 60, ["#ffd479", "#63e6ff", "#a68cff", "#ffffff", "#6dffb4"]);
    sfx.win();
  }

  /* ---------------- Butonlar ---------------- */
  soundBtn.addEventListener("click", function () {
    const muted = sfx.toggle();
    soundBtn.textContent = muted ? "🔇 Ses kapalı" : "🔊 Ses";
  });
  if (sfx.isMuted()) soundBtn.textContent = "🔇 Ses kapalı";

  flipBtn.addEventListener("click", function () {
    orientation = orientation === "white" ? "black" : "white";
    selected = null;
    renderBoard();
    sfx.click();
  });

  undoBtn.addEventListener("click", async function () {
    if (!state || busy || !state.can_undo) return;
    busy = true;
    stopPolling();
    const res = await postJSON("/api/game/undo", { game_id: state.id });
    busy = false;
    if (!res.ok) {
      toast(res.error || "Geri alınamadı.");
      render();
      return;
    }
    state = res.state;
    selected = null;
    resultShownFor = null;
    shownOfferKey = null;
    closeModal();
    lastEventId = maxEventId(state);
    if (state.bot_thinking) {
      thinkStart = Date.now();
      startPolling();
    }
    render();
  });

  resignBtn.addEventListener("click", async function () {
    if (!state || state.result) return;
    if (!window.confirm("Terk etmek istediğine emin misin? Ron üzülür.")) return;
    busy = true;
    stopPolling();
    const res = await postJSON("/api/game/resign", { game_id: state.id });
    busy = false;
    if (!res.ok) {
      toast(res.error || "İşlem olmadı.");
      render();
      return;
    }
    state = res.state;
    shownOfferKey = null;
    render();
  });

  newBtn.addEventListener("click", function () { location.reload(); });

  sidePanel.addEventListener("click", function (event) {
    if (event.target.closest("#drawCard") || event.target.closest("#deck")) drawCard();
    if (event.target.closest("#showHint")) flashHint();
    const pieceBtn = event.target.closest("[data-enh-piece]");
    if (pieceBtn) {
      pendingAction = { type: "mercenary", piece: pieceBtn.dataset.enhPiece };
      selected = null;
      renderSide();
      renderBoard(true);
      return;
    }
    const guardBtn = event.target.closest("[data-enh-guard]");
    if (guardBtn) {
      sendEnhancedAction({ action: "guard", square: guardBtn.dataset.enhGuard });
      return;
    }
    const useBtn = event.target.closest("[data-enh-use]");
    if (useBtn) {
      const key = useBtn.dataset.enhUse;
      selected = null;
      if (key === "rage" || key === "deus") {
        sendEnhancedAction({ action: "activate", item: key });
        return;
      }
      const map = { mercenary: "mercenary-choice", walls: "walls", mirror: "mirror", freeze: "freeze", teleport: "teleport", moles: "mole" };
      const type = map[key] || key;
      if (pendingAction && pendingAction.type === type) pendingAction = null;
      else if (type === "freeze" || type === "walls") pendingAction = { type: type, picks: [] };
      else if (type === "mirror" || type === "teleport") pendingAction = { type: type, from: null };
      else pendingAction = { type: type };
      renderSide();
      renderBoard(true);
      return;
    }
    if (event.target.closest("#enhCancel")) {
      pendingAction = null;
      renderSide();
      renderBoard(true);
      return;
    }
  });
  sidePanel.addEventListener("keydown", function (event) {
    if ((event.key === "Enter" || event.key === " ") && event.target.id === "deck") {
      event.preventDefault();
      drawCard();
    }
  });

  function flashHint() {
    if (!state || !state.coach) return;
    const from = state.coach.best_from;
    const to = state.coach.best_to;
    if (!from || !to) return;
    [from, to].forEach(function (sq) {
      const cell = boardEl.querySelector('[data-sq="' + sq + '"]');
      if (cell) {
        cell.classList.add("hintflash");
        setTimeout(function () { cell.classList.remove("hintflash"); }, 2200);
      }
    });
    sfx.click();
  }

  /* ---------------- Render ---------------- */
  function render() {
    syncInactivity();
    renderBoard();
    renderPlayers();
    renderStatus();
    renderSide();
    renderMoves();
    updateButtons();
    if (!state || !state.result) boardEl.classList.remove("golden-w", "golden-b");
    renderEnhFeed();
    handleBillEvents(0);
    if (state && state.bill && state.bill.offer && !state.result) {
      showBillOfferModal();
    } else if (state && state.bill && !state.bill.offer) {
      shownOfferKey = null;
    }
    maybeShowResult();
  }

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      if (selected) {
        selected = null;
        renderBoard();
      }
    }
  });

  // Düşünme sayacını canlı tut
  setInterval(function () {
    if (state && state.bot_thinking && !state.result) renderStatus();
  }, 500);

  start();
})();