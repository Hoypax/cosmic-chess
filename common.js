/* Ortak: yıldız alanı, ses efektleri, küçük yardımcılar */
(function () {
  "use strict";

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ---------------- Yıldız alanı ---------------- */
  function initStars() {
    const canvas = document.getElementById("stars");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    let w = 0, h = 0, stars = [], shots = [], raf = null, dpr = 1;

    function resize() {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = canvas.clientWidth;
      h = canvas.clientHeight;
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const count = Math.min(220, Math.floor((w * h) / 9000));
      stars = Array.from({ length: count }, () => ({
        x: Math.random() * w,
        y: Math.random() * h,
        r: Math.random() * 1.5 + 0.3,
        a: Math.random() * 0.7 + 0.25,
        tw: Math.random() * 0.02 + 0.004,
        dx: (Math.random() - 0.5) * 0.06,
        dy: Math.random() * 0.08 + 0.015,
        hue: Math.random() < 0.2 ? 195 : 220,
      }));
    }

    function spawnShot() {
      if (reduceMotion) return;
      shots.push({
        x: Math.random() * w * 0.8,
        y: Math.random() * h * 0.5,
        len: Math.random() * 120 + 80,
        speed: Math.random() * 7 + 5,
        life: 1,
      });
    }

    function draw() {
      ctx.clearRect(0, 0, w, h);
      for (const s of stars) {
        s.a += s.tw;
        if (s.a > 0.95 || s.a < 0.15) s.tw *= -1;
        s.x += s.dx;
        s.y += s.dy;
        if (s.y > h + 2) { s.y = -2; s.x = Math.random() * w; }
        if (s.x > w + 2) s.x = -2;
        if (s.x < -2) s.x = w + 2;
        ctx.beginPath();
        ctx.fillStyle = "hsla(" + s.hue + ", 100%, " + (72 + s.r * 8) + "%, " + s.a + ")";
        ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2);
        ctx.fill();
      }
      for (let i = shots.length - 1; i >= 0; i--) {
        const sh = shots[i];
        const grad = ctx.createLinearGradient(sh.x, sh.y, sh.x - sh.len, sh.y - sh.len * 0.5);
        grad.addColorStop(0, "rgba(150,230,255," + sh.life + ")");
        grad.addColorStop(1, "rgba(150,230,255,0)");
        ctx.strokeStyle = grad;
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.moveTo(sh.x, sh.y);
        ctx.lineTo(sh.x - sh.len, sh.y - sh.len * 0.5);
        ctx.stroke();
        sh.x += sh.speed;
        sh.y += sh.speed * 0.5;
        sh.life -= 0.012;
        if (sh.life <= 0 || sh.x > w + 200) shots.splice(i, 1);
      }
      raf = requestAnimationFrame(draw);
    }

    resize();
    window.addEventListener("resize", resize);
    draw();
    setInterval(spawnShot, 5200);
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) { cancelAnimationFrame(raf); raf = null; }
      else if (!raf) draw();
    });
  }

  /* ---------------- Ses ---------------- */
  const SFX = (function () {
    let ctx = null;
    let muted = localStorage.getItem("ks_muted") === "1";
    function ac() {
      if (!ctx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return null;
        ctx = new AC();
      }
      if (ctx.state === "suspended") ctx.resume();
      return ctx;
    }
    function tone(freq, dur, type, gain, delay) {
      if (muted) return;
      const c = ac();
      if (!c) return;
      const t0 = c.currentTime + (delay || 0);
      const osc = c.createOscillator();
      const g = c.createGain();
      osc.type = type || "sine";
      osc.frequency.setValueAtTime(freq, t0);
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.exponentialRampToValueAtTime(gain || 0.05, t0 + 0.012);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
      osc.connect(g).connect(c.destination);
      osc.start(t0);
      osc.stop(t0 + dur + 0.03);
    }
    function noise(dur, gain) {
      if (muted) return;
      const c = ac();
      if (!c) return;
      const len = Math.floor(c.sampleRate * dur);
      const buf = c.createBuffer(1, len, c.sampleRate);
      const data = buf.getChannelData(0);
      for (let i = 0; i < len; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / len);
      const src = c.createBufferSource();
      const g = c.createGain();
      const f = c.createBiquadFilter();
      f.type = "bandpass";
      f.frequency.value = 900;
      src.buffer = buf;
      g.gain.value = gain || 0.09;
      src.connect(f).connect(g).connect(c.destination);
      src.start();
    }
    return {
      move: function () { tone(430, 0.07, "triangle", 0.05); },
      capture: function () { noise(0.12, 0.09); tone(190, 0.12, "sawtooth", 0.04); },
      check: function () { tone(740, 0.1, "square", 0.045); tone(980, 0.12, "square", 0.04, 0.09); },
      click: function () { tone(620, 0.04, "sine", 0.03); },
      win: function () { [523, 659, 784, 1047].forEach(function (f, i) { tone(f, 0.22, "triangle", 0.06, i * 0.12); }); },
      lose: function () { [392, 330, 262].forEach(function (f, i) { tone(f, 0.3, "sine", 0.06, i * 0.16); }); },
      bill: function () { tone(70, 0.9, "sawtooth", 0.08); tone(46, 1.4, "sine", 0.09, 0.1); noise(0.5, 0.05); },
      card: function () { noise(0.09, 0.06); tone(580, 0.09, "triangle", 0.045, 0.04); },
      toggle: function () {
        muted = !muted;
        localStorage.setItem("ks_muted", muted ? "1" : "0");
        if (!muted) tone(700, 0.08, "sine", 0.05);
        return muted;
      },
      isMuted: function () { return muted; },
    };
  })();

  /* ---------------- Yardımcılar ---------------- */
  function typeText(el, text, speed) {
    if (!el) return;
    if (reduceMotion) { el.textContent = text; return; }
    el.textContent = "";
    let i = 0;
    clearInterval(el._tw);
    el._tw = setInterval(function () {
      el.textContent = text.slice(0, i);
      i += 1;
      if (i > text.length) clearInterval(el._tw);
    }, speed || 16);
  }

  function postJSON(url, body) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }).then(function (r) {
      return r.json().catch(function () { return { ok: false, error: "Sunucu cevap vermedi." }; });
    }).catch(function () {
      return { ok: false, error: "Bağlantı koptu. Uzayda bir yerlerde bir kablo çıktı." };
    });
  }

  function el(tag, cls, html) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (html !== undefined) node.innerHTML = html;
    return node;
  }

  function toast(msg) {
    let box = document.getElementById("toast");
    if (!box) {
      box = el("div", "toast");
      box.id = "toast";
      document.body.appendChild(box);
    }
    box.textContent = msg;
    box.classList.add("show");
    clearTimeout(box._t);
    box._t = setTimeout(function () { box.classList.remove("show"); }, 3200);
  }

  initStars();

  window.KS = {
    reduceMotion: reduceMotion,
    initStars: initStars,
    sfx: SFX,
    typeText: typeText,
    postJSON: postJSON,
    el: el,
    toast: toast,
  };
})();