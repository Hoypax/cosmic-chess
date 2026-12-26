"""Stockfish 19 köprüsü.

- Bot hamleleri Stockfish ile seçilir (ELO / derinlik / hash ayarları ile).
- Maç bitince her hamle Stockfish tarafından tekrar değerlendirilir ve
  resmi satranç etiketleri verilir: ?? Vahim hata, ? Hata, ?! Şüpheli,
  !? İlginç, ! Göz alıcı, !! Parlak, ★ En iyi hamle.

Stockfish programı yoksa ilk ihtiyaçta indirilir (cloudflared gibi).
İndirilemezse app.py kendi motoruna (engine.py) geri döner.
"""
import os
import platform
import queue
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.request

import chess

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BIN_PATH = os.environ.get("KS_STOCKFISH") or os.path.join(BASE_DIR, "stockfish")

_LOCK = threading.Lock()
_STATE = {"ready": None, "tried_at": 0.0, "error": None, "source": None}
_RETRY_AFTER = 60.0
_DL_URL = "https://github.com/official-stockfish/Stockfish/releases/latest/download/"


def _tar_name():
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        return "stockfish-linux-x86-64-universal.tar.gz"
    if machine in ("aarch64", "arm64"):
        return "stockfish-linux-arm64-universal.tar.gz"
    if machine == "riscv64":
        return "stockfish-linux-riscv64-universal.tar.gz"
    return None


def _find_existing():
    if BIN_PATH and os.path.isfile(BIN_PATH) and os.access(BIN_PATH, os.X_OK):
        return BIN_PATH
    found = shutil.which("stockfish")
    if found:
        return found
    return None


def _download(log=print):
    tar_name = _tar_name()
    if not tar_name:
        raise RuntimeError("Bu işlemci mimarisi için Stockfish paketi yok.")
    url = _DL_URL + tar_name
    tmp_dir = tempfile.mkdtemp(prefix="ks_sf_")
    try:
        tar_path = os.path.join(tmp_dir, tar_name)
        log(f"[stockfish] İndiriliyor: {url}")
        req = urllib.request.Request(url, headers={"User-Agent": "kozmik-satranc"})
        with urllib.request.urlopen(req, timeout=240) as resp, open(tar_path, "wb") as fh:
            while True:
                chunk = resp.read(1024 * 512)
                if not chunk:
                    break
                fh.write(chunk)
        best_member = None
        with tarfile.open(tar_path, "r:gz") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                base = os.path.basename(member.name).lower()
                if "stockfish" not in base or base.endswith((".txt", ".md", ".cff")):
                    continue
                if best_member is None or member.size > best_member.size:
                    best_member = member
            if best_member is None:
                raise RuntimeError("Paketin içinde Stockfish çalıştırılabilir dosyası bulunamadı.")
            src = tf.extractfile(best_member)
            tmp_bin = BIN_PATH + ".tmp"
            with open(tmp_bin, "wb") as out:
                shutil.copyfileobj(src, out, length=1024 * 1024)
        os.chmod(tmp_bin, 0o755)
        os.replace(tmp_bin, BIN_PATH)
        log("[stockfish] Kuruldu: " + BIN_PATH)
        return BIN_PATH
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def ensure(log=print, force=False):
    """Stockfish çalıştırılabilir dosyasının yolunu döndürür; yoksa indirir."""
    found = _find_existing()
    if found:
        _STATE["ready"] = found
        return found
    with _LOCK:
        found = _find_existing()
        if found:
            _STATE["ready"] = found
            return found
        now = time.time()
        if not force and _STATE["tried_at"] and now - _STATE["tried_at"] < _RETRY_AFTER:
            return None
        _STATE["tried_at"] = now
        try:
            path = _download(log=log)
            _STATE["ready"] = path
            _STATE["error"] = None
            return path
        except Exception as exc:  # indirilemedi: iç motor kullanılacak
            _STATE["ready"] = None
            _STATE["error"] = str(exc)
            log(f"[stockfish] Kullanılamıyor: {exc}")
            return None


def available(log=print):
    return bool(ensure(log=log))


class UCIEngine:
    """Tek Stockfish süreci: komut gönder, bestmove satırına kadar oku."""

    def __init__(self, path, hash_mb=64, limit_elo=None, skill=None, timeout=20.0):
        self.timeout = timeout
        self.proc = subprocess.Popen(
            [path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        # Okuyucu iş parçacığı: select() metin modunda tampon yüzünden yanıltıyor.
        self._lines = queue.Queue()
        self._reader = threading.Thread(target=self._pump, daemon=True)
        self._reader.start()
        self._send("uci")
        self._read_until("uciok")
        self._send(f"setoption name Hash value {max(1, int(hash_mb))}")
        self._send("setoption name Threads value 1")
        if limit_elo is not None:
            self._send("setoption name UCI_LimitStrength value true")
            self._send(f"setoption name UCI_Elo value {int(limit_elo)}")
        if skill is not None:
            self._send(f"setoption name Skill Level value {int(skill)}")
        self._send("isready")
        self._read_until("readyok")

    def _send(self, text):
        self.proc.stdin.write(text + "\n")
        self.proc.stdin.flush()

    def _pump(self):
        try:
            for line in self.proc.stdout:
                self._lines.put(line.rstrip("\n"))
        except Exception:
            pass
        finally:
            self._lines.put(None)

    def _readline(self):
        try:
            line = self._lines.get(timeout=self.timeout)
        except queue.Empty:
            return None
        if line is None:
            self._lines.put(None)  # sonraki çağrılar da hemen bitsin
            return None
        return line

    def _read_until(self, token):
        while True:
            line = self._readline()
            if line is None:
                raise RuntimeError("Stockfish yanıt vermedi (" + token + ")")
            if line.strip() == token or line.startswith(token):
                return line

    def analyse(self, board, depth=None, movetime=None):
        """Döndürür: (en iyi hamle UCI veya None, {"cp": x} | {"mate": n})."""
        self._send("ucinewgame")
        self._send("position fen " + board.fen())
        go = "go"
        if depth:
            go += f" depth {int(depth)}"
        if movetime:
            go += f" movetime {int(movetime)}"
        if go == "go":
            go = "go depth 6"
        self._send(go)
        best = None
        score = {"cp": 0}
        while True:
            line = self._readline()
            if line is None:
                raise RuntimeError("Stockfish zaman aşımı")
            if line.startswith("info ") and " score " in line and " pv " in line:
                parts = line.split()
                try:
                    idx = parts.index("score")
                    kind = parts[idx + 1]
                    val = int(parts[idx + 2])
                    if kind == "cp":
                        score = {"cp": val}
                    elif kind == "mate":
                        score = {"mate": val}
                except (ValueError, IndexError):
                    pass
            elif line.startswith("bestmove"):
                bits = line.split()
                if len(bits) > 1 and bits[1] not in ("(none)", "0000"):
                    best = bits[1]
                break
        return best, score

    def close(self):
        try:
            self._send("quit")
        except Exception:
            pass
        try:
            self.proc.wait(timeout=2)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass


def _pick_move(board, uci):
    if not uci:
        return None
    try:
        mv = chess.Move.from_uci(uci)
    except ValueError:
        return None
    if mv in board.legal_moves:
        return mv
    # Terfi harfi olmadan gelen hamle (nadir)
    try:
        mv2 = chess.Move.from_uci(uci[:4])
    except ValueError:
        return None
    for legal in board.legal_moves:
        if legal.from_square == mv2.from_square and legal.to_square == mv2.to_square:
            return legal
    return None


def choose_move(board, cfg, elo=None, log=None):
    """Bot için Stockfish hamlesi. Uygun değilse None döner (çağıran iç motora düşer)."""
    import random

    say = log if log else (lambda _m: None)
    moves = list(board.legal_moves)
    if not moves:
        return None
    path = ensure(log=say)
    if not path:
        return None
    elo = int(elo or cfg.get("elo") or 1000)
    rnd = float(cfg.get("random", 0.0) or 0.0)
    if rnd > 0 and random.random() < rnd:
        pick = random.choice(moves)
        say(f"Stockfish: hata payı (%{int(rnd * 100)}) devreye girdi → {board.san(pick)}")
        return pick
    depth = int(cfg.get("depth", 3) or 3)
    movetime = int(cfg.get("movetime", min(900, 150 + depth * 130)))
    hash_mb = int(cfg.get("hash_mb", 64))
    limit_elo = None
    skill = None
    if elo >= 1320:
        limit_elo = min(elo, 2850)
    else:
        skill = 0 if elo < 600 else 2
    eng = None
    try:
        eng = UCIEngine(path, hash_mb=hash_mb, limit_elo=limit_elo, skill=skill)
        best, score = eng.analyse(board, depth=depth, movetime=movetime)
        pick = _pick_move(board, best)
        if pick is not None:
            say(
                f"Stockfish {elo} ELO | hash {hash_mb} MB | derinlik {depth} | "
                f"skor {score} | hamle {board.san(pick)}"
            )
            return pick
    except Exception as exc:
        say(f"Stockfish hatası: {exc} → iç motor kullanılacak")
        return None
    finally:
        if eng is not None:
            eng.close()
    return None


# ---------------------------------------------------------------------------
# Maç sonu analizi
# ---------------------------------------------------------------------------

VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
MATE_CP = 10000

LABEL_BLUNDER = ("??", "Vahim hata")
LABEL_MISTAKE = ("?", "Hata")
LABEL_INACCURACY = ("?!", "Şüpheli hamle")
LABEL_INTERESTING = ("!?", "İlginç hamle")
LABEL_GOOD = ("✓", "İyi hamle")
LABEL_BEST = ("★", "En iyi hamle")
LABEL_GREAT = ("!", "Göz alıcı hamle")
LABEL_BRILLIANT = ("!!", "Parlak hamle")


def _white_cp(board, score):
    """Stockfish skorunu beyaz bakışına çevir (santipiyon)."""
    if "mate" in score:
        m = score["mate"]
        val = MATE_CP - abs(m) * 100
        if m < 0:
            val = -val
    else:
        val = score.get("cp", 0)
    return val if board.turn == chess.WHITE else -val


def _material_for(board, color):
    total = 0
    for sq in chess.SQUARES:
        p = board.piece_at(sq)
        if p is not None and p.color == color and p.piece_type != chess.KING:
            total += VALUES[p.piece_type]
    return total


def _label_for(best, loss, sacrifice, before, after):
    if best:
        if sacrifice and after >= 100:
            return LABEL_BRILLIANT
        if before <= 50 and after >= 150:
            return LABEL_GREAT
        return LABEL_BEST
    if loss < 30:
        return LABEL_GOOD
    if loss < 80:
        return LABEL_INTERESTING
    if loss < 150:
        return LABEL_INACCURACY
    if loss < 300:
        return LABEL_MISTAKE
    return LABEL_BLUNDER


def analyse_game(start_fen, uci_moves, depth=7, movetime=90, log=print):
    """Her hamle için Stockfish değerlendirmesi ve etiket.

    Döndürür: {"moves": [...], "summary": {...}} ya da None (Stockfish yoksa).
    """
    path = ensure(log=log)
    if not path:
        return None
    board = chess.Board(start_fen) if start_fen else chess.Board()
    n = len(uci_moves)
    if n == 0:
        return {"moves": [], "summary": None}
    eng = UCIEngine(path, hash_mb=64)
    try:
        evals = []
        bests = []
        for i in range(n + 1):
            best_u, score = eng.analyse(board, depth=depth, movetime=movetime)
            evals.append(_white_cp(board, score))
            bests.append(best_u)
            if i < n:
                try:
                    board.push(chess.Move.from_uci(uci_moves[i]))
                except ValueError:
                    evals.append(evals[-1])
                    bests.append(None)
                    break
    finally:
        eng.close()

    out = []
    summary = {
        "white": {"best": 0, "great": 0, "brilliant": 0, "good": 0, "interesting": 0,
                  "inaccuracy": 0, "mistake": 0, "blunder": 0},
        "black": {"best": 0, "great": 0, "brilliant": 0, "good": 0, "interesting": 0,
                  "inaccuracy": 0, "mistake": 0, "blunder": 0},
    }
    key_of = {
        LABEL_BEST: "best", LABEL_GREAT: "great", LABEL_BRILLIANT: "brilliant",
        LABEL_GOOD: "good", LABEL_INTERESTING: "interesting",
        LABEL_INACCURACY: "inaccuracy", LABEL_MISTAKE: "mistake", LABEL_BLUNDER: "blunder",
    }
    board = chess.Board(start_fen) if start_fen else chess.Board()
    for i, uci in enumerate(uci_moves):
        if i + 1 >= len(evals):
            break
        mover = board.turn
        color_key = "white" if mover == chess.WHITE else "black"
        san = uci
        try:
            mv = chess.Move.from_uci(uci)
            if mv in board.legal_moves:
                san = board.san(mv)
        except ValueError:
            mv = None
        sign = 1 if mover == chess.WHITE else -1
        before = evals[i] * sign
        after = evals[i + 1] * sign
        loss = max(0, before - after)
        best = (uci == bests[i]) if bests[i] else False
        sacrifice = False
        mat_before = _material_for(board, mover)
        mat_after = mat_before
        if mv is not None:
            victim = board.piece_at(mv.to_square)
            if victim is not None:
                mat_after -= VALUES[victim.piece_type]
            if mv.promotion:
                mat_after += VALUES[mv.promotion] - 1
            if board.is_en_passant(mv):
                ep_sq = chess.square(chess.square_file(mv.to_square),
                                     chess.square_rank(mv.from_square))
                mat_after -= 1
            sacrifice = (mat_before - mat_after) >= 2
        pair = _label_for(best, loss, sacrifice, before, after)
        pushed = False
        if mv is not None and mv in board.legal_moves:
            board.push(mv)
            pushed = True
        out.append({
            "n": i + 1,
            "color": color_key,
            "san": san,
            "uci": uci,
            "label": pair[0],
            "text": pair[1],
            "loss": int(round(loss)),
            "eval": round(after / 100.0, 2),
            "best": bests[i],
            "fen": board.fen() if pushed else None,
        })
        summary[color_key][key_of[pair]] += 1
        if not pushed:
            break
    return {"moves": out, "summary": summary, "start_fen": start_fen or chess.STARTING_FEN}