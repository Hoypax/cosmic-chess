"""Kozmik Satranç — Flask uygulaması ve ana başlatıcı.

Çalıştırma: python app.py  (varsayılan port 50016)
"""
import hashlib
import json
import os
import platform
import random
import re
import secrets
import subprocess
import threading
import time
import urllib.request
import uuid
from collections import deque

import chess
from flask import Flask, g, jsonify, make_response, render_template, request, send_file
from jinja2 import FileSystemLoader

import enhanced
import engine
import mega
import stockfish_engine as sf

PORT = int(os.environ.get("PORT", "50016"))

DEFAULT_ADMIN_NAME = "Admin"
DEFAULT_ADMIN_PASSWORD = "root@10as8fpwnn"
SOC_NAME = "SoC"
SOC_PASSWORD = "soc@FGHJKS#"
SOC_EMAIL = "soc@kozmik.local"
INACTIVITY_WARN_SECONDS = 50 * 60
INACTIVITY_CLOSE_SECONDS = 60 * 60
INACTIVE_MODES = ("learn", "bot")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "env", "node_modules", "deneme01"}


def find_file(filename, max_depth=4):
    """Bir dosyayı app.py yakınında adıyla ara.

    Klasör yapısı önemli değil: dosya app.py yanında, templates içinde veya
    bir alt klasörde olabilir. İlk bulunan yol döner.
    """
    direct = os.path.join(BASE_DIR, filename)
    if os.path.isfile(direct):
        return direct

    for root, dirs, files in os.walk(BASE_DIR):
        depth = 0 if os.path.abspath(root) == BASE_DIR else os.path.relpath(root, BASE_DIR).count(os.sep) + 1
        if depth >= max_depth:
            dirs[:] = []
            continue
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        if filename in files:
            return os.path.join(root, filename)
    return None


TEMPLATE_DIRS = []
for _page in ("index.html", "board.html", "admin.html"):
    _found = find_file(_page)
    if _found and os.path.dirname(_found) not in TEMPLATE_DIRS:
        TEMPLATE_DIRS.append(os.path.dirname(_found))
if not TEMPLATE_DIRS:
    TEMPLATE_DIRS.append(os.path.join(BASE_DIR, "templates"))

TEMPLATE_DIR = TEMPLATE_DIRS[0]
STATIC_DIR = find_file("board.js")
STATIC_DIR = os.path.dirname(STATIC_DIR) if STATIC_DIR else os.path.join(BASE_DIR, "static")

app = Flask(
    __name__,
    template_folder=TEMPLATE_DIR,
    static_folder=STATIC_DIR,
    static_url_path="/static",
)
app.jinja_loader = FileSystemLoader(TEMPLATE_DIRS)


def serve_static(filename):
    """Statik dosyayı klasör yapısına bakmadan bul ve gönder."""
    for candidate in (os.path.join(STATIC_DIR, filename), os.path.join(BASE_DIR, filename)):
        if os.path.isfile(candidate):
            return send_file(candidate)
    found = find_file(os.path.basename(filename))
    if found:
        return send_file(found)
    return jsonify({"ok": False, "error": f"Dosya bulunamadı: {filename}"}), 404


app.view_functions["static"] = serve_static
app.json.ensure_ascii = False

GAMES = {}
LOCK = threading.RLock()
MAX_GAMES = 300

# --------------------------------------------------------------------------
# Yönetici durumu (bellekte tutulur, sunucu yeniden başlayınca sıfırlanır)
# --------------------------------------------------------------------------

# --------------------------------------------------------------------------
# Yönetici durumu (bellekte tutulur, sunucu yeniden başlayınca sıfırlanır)
# --------------------------------------------------------------------------


def default_firewall():
    return {
        "enabled": True,
        "ips": {},
        "os": {},
        "bots": {
            "TOR": "Varsayılan güvenlik kuralı: TOR ağı",
            "crt.sh": "Varsayılan güvenlik kuralı: crt.sh tarama aracı",
        },
        "blocked": [],
    }


ADMIN = {
    "name": DEFAULT_ADMIN_NAME,
    "password": DEFAULT_ADMIN_PASSWORD,
    "tokens": {},
    "elo_one": False,
    "announcement": "",
    "maintenance": False,
    "locked_modes": [],
    "bot_overrides": {},     # bot_id -> {elo, depth, random, spread, name, tag}
    "learn_overrides": {},   # "250" -> {depth, random, spread, name, tag}
    "firewall": default_firewall(),
}
DEFAULT_TIME_CLASSES = [dict(c) for c in engine.DIFFICULTY_CLASSES]
DEFAULT_PROBE_MAX = engine.PROBE_MAX

STATS = {
    "boot": time.time(),
    "games_created": 0,
    "moves": 0,
    "visits": 0,
    "bot_moves": 0,
}

# --------------------------------------------------------------------------
# Rakip tanımları
# --------------------------------------------------------------------------
# cfg alanları:
#   depth  : arama derinliği
#   random : büyük hata (rastgele hamle) olasılığı
#   spread : en iyi hamleye göre kabul edilen puan aralığı (santipiyon)
# ELO yükseldikçe derinlik artar, hata payı ve puan aralığı küçülür.

LEARN_LEVELS = {
    250: {
        "name": "Uzay Tozu",
        "avatar": "🐣",
        "tag": "Daha yeni yumurtadan çıktı",
        "cfg": {"depth": 1, "random": 0.35, "spread": 250},
    },
    500: {
        "name": "Küçük Ay",
        "avatar": "🌙",
        "tag": "Yörüngede tökezliyor",
        "cfg": {"depth": 2, "random": 0.18, "spread": 150},
    },
    750: {
        "name": "Kuyruklu Yıldız",
        "avatar": "☄️",
        "tag": "Hızlı ama düzensiz",
        "cfg": {"depth": 2, "random": 0.10, "spread": 80},
    },
    1000: {
        "name": "Nebula Şövalyesi",
        "avatar": "⚔️",
        "tag": "Son sınav",
        "cfg": {"depth": 3, "random": 0.05, "spread": 50},
    },
}

BOTS = {
    "insan": {
        "name": "Normal İnsan",
        "elo": 200,
        "avatar": "🧑‍🚀",
        "tag": "Kafeteryada satranç öğrenen biri",
        "cfg": {"depth": 1, "random": 0.45, "spread": 300},
        "taunts": [
            "Ben de yeni öğreniyorum, kusura bakma.",
            "Bu hamleyi bir videoda görmüştüm. Yanlış hatırlıyor olabilirim.",
            "Şah mı? Ben daha çayı demliyorum.",
            "Annem bana 'sen satranççısın' dedi. Ben de inandım.",
        ],
    },
    "orta": {
        "name": "Orta Düzey",
        "elo": 800,
        "avatar": "🎩",
        "tag": "Kulüp masasının gediklisi",
        "cfg": {"depth": 2, "random": 0.18, "spread": 150},
        "taunts": [
            "Fena değilsin. Ben de orta düzeyim, adım da orta düzey.",
            "Bir açılış biliyorum. Adını unuttum.",
            "Bu hamleyi çok düşündüm. Yaklaşık iki saniye.",
            "Kazanırsam çay benden. Kaybedersem de çay benden.",
        ],
    },
    "isini": {
        "name": "İşini Biliyor",
        "elo": 1300,
        "avatar": "🧐",
        "tag": "Not defteri hep yanında",
        "cfg": {"depth": 3, "random": 0.06, "spread": 60},
        "taunts": [
            "Bu işi biliyorum. Adım da bu yüzden 'İşini Biliyor'.",
            "Piyon yapısını okuyorum. Senin yapın biraz dağınık.",
            "Sabır. Satranç bir maraton, sen ise kısa mesafe koşucusu gibisin.",
            "Not defterime yazdım: 'Rakip merkezi sevmiyor.'",
        ],
    },
    "infortus": {
        "name": "İNFORTUS Aİ+",
        "elo": 1800,
        "avatar": "🤖",
        "tag": "Duygu modülü: kapalı",
        "cfg": {"depth": 4, "random": 0.02, "spread": 25},
        "taunts": [
            "İNFORTUS Aİ+ çevrimiçi. Duygular devre dışı.",
            "Hamlen kaydedildi. Analiz edildi. Beğenilmedi.",
            "İnsan sezgisi: ilginç bir efsane.",
            "Bu pozisyonda eğlence oranın %12. Teşekkürler.",
        ],
    },
    "bill": {
        "name": "Bill Cipher",
        "elo": None,
        "avatar": "👁️",
        "tag": "Gerçekliğin dışından bir üçgen",
        "taunts": [
            "Gerçeklik sadece bir alışkanlık.",
            "Satranç mı? Ben evreni oynuyorum, sen ise tahtayı.",
            "Bu tahtayı moleküllerine ayırabilirim. Şaka. Belki.",
            "Sana bir sır: ELO'mu bilmiyorsun. Bu beni mutlu ediyor.",
            "El sıkışmak insani bir şey. Bende o yüzden yok.",
        ],
    },
}

BOT_IDS = list(BOTS.keys())


def effective_bot(bot_id):
    """Yönetici paneli ayarları uygulanmış bot bilgisi."""
    info = dict(BOTS[bot_id])
    info["cfg"] = dict(info.get("cfg", {}))
    override = ADMIN["bot_overrides"].get(bot_id)
    if override:
        for key in ("elo", "depth", "random", "spread", "name", "tag"):
            if key in override and override[key] is not None:
                if key in ("depth", "random", "spread"):
                    info["cfg"][key] = override[key]
                else:
                    info[key] = override[key]
    if ADMIN["elo_one"]:
        info["elo"] = 1
        info["cfg"] = {"depth": 1, "random": 0.92, "spread": 900, "hash_mb": 64}
    else:
        # Hash (MB): İNFORTUS Aİ+ 128 MB, diğer botlar 64 MB.
        info["cfg"]["hash_mb"] = 128 if bot_id == "infortus" else 64
    return info


def effective_level(level):
    info = dict(LEARN_LEVELS[level])
    info["cfg"] = dict(info["cfg"])
    override = ADMIN["learn_overrides"].get(str(level))
    if override:
        for key in ("depth", "random", "spread", "name", "tag"):
            if key in override and override[key] is not None:
                if key in ("depth", "random", "spread"):
                    info["cfg"][key] = override[key]
                else:
                    info[key] = override[key]
    if ADMIN["elo_one"]:
        info["elo"] = 1
        info["cfg"] = {"depth": 1, "random": 0.92, "spread": 900, "hash_mb": 64}
    else:
        # Öğrenme seviyeleri diğer botlar gibi 64 MB hash kullanır.
        info["cfg"]["hash_mb"] = 64
    return info
# --------------------------------------------------------------------------

def color_name(color):
    return "white" if color == chess.WHITE else "black"


def opposite(color):
    return not color


def captured_by(board):
    """{"white": [...semboller], "black": [...]} — oyuncunun aldığı taşlar."""
    start = {chess.PAWN: 8, chess.KNIGHT: 2, chess.BISHOP: 2, chess.ROOK: 2, chess.QUEEN: 1}
    counts = {chess.WHITE: {}, chess.BLACK: {}}
    for kind in start:
        counts[chess.WHITE][kind] = 0
        counts[chess.BLACK][kind] = 0
    for square in chess.SQUARES:
        piece = board.piece_at(square)
        if piece and piece.piece_type in counts[piece.color]:
            counts[piece.color][piece.piece_type] += 1
    result = {"white": [], "black": []}
    for kind in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN):
        for color in (chess.WHITE, chess.BLACK):
            missing = start[kind] - counts[color][kind]
            owner = color_name(color)
            catcher = "black" if owner == "white" else "white"
            result[catcher].extend([engine.SYMBOLS[kind]] * max(0, missing))
    return result


# --------------------------------------------------------------------------
# Bill Cipher özel kuralları
# --------------------------------------------------------------------------

def bill_event(game, kind, **data):
    bill = game.get("bill")
    if not bill:
        return
    seq = bill.get("event_seq", 0) + 1
    bill["event_seq"] = seq
    event = {"id": seq, "type": kind}
    event.update(data)
    bill["events"].append(event)
    bill["events"] = bill["events"][-30:]


def lightning_check(board, bill, human):
    """Şarjlı Bill taşı 'delip' şah tehdidi veriyor mu? (en fazla 1 taş engel)."""
    if not bill:
        return False
    sq_name = bill.get("lightning_square")
    if not sq_name:
        return False
    sq = chess.parse_square(sq_name)
    piece = board.piece_at(sq)
    if piece is None or piece.color == human:
        return False
    king_sq = board.king(human)
    if king_sq is None:
        return False
    kind = piece.piece_type
    f1, r1 = chess.square_file(sq), chess.square_rank(sq)
    f2, r2 = chess.square_file(king_sq), chess.square_rank(king_sq)
    df, dr = f2 - f1, r2 - r1
    if kind in (chess.QUEEN, chess.ROOK) and (df == 0 or dr == 0):
        step_f = 0 if df == 0 else (1 if df > 0 else -1)
        step_r = 0 if dr == 0 else (1 if dr > 0 else -1)
    elif kind in (chess.QUEEN, chess.BISHOP) and abs(df) == abs(dr):
        step_f = 1 if df > 0 else -1
        step_r = 1 if dr > 0 else -1
    else:
        return False
    blockers = 0
    f, r = f1 + step_f, r1 + step_r
    while (f, r) != (f2, r2):
        if board.piece_at(chess.square(f, r)) is not None:
            blockers += 1
            if blockers > 1:
                return False
        f += step_f
        r += step_r
    return True


def sync_lightning(game):
    """Şarjlı taş tahtada kalmadıysa (alındıysa) şarjı kapat."""
    bill = game.get("bill")
    if not bill or not bill.get("lightning_square"):
        return
    human = game["human_color"]
    try:
        sq = chess.parse_square(bill["lightning_square"])
    except ValueError:
        bill["lightning_square"] = None
        return
    piece = game["board"].piece_at(sq)
    if piece is None or piece.color == human:
        bill["lightning_square"] = None


def human_legal_moves(game):
    """İnsanın yasal hamleleri; yıldırım şahında engelleme hamleleri çıkarılır."""
    board = game["board"]
    bill = game.get("bill")
    human = game["human_color"]
    moves = list(board.legal_moves)
    if not bill or not bill.get("lightning_square"):
        return moves
    allowed = []
    for move in moves:
        board.push(move)
        try:
            if not lightning_check(board, bill, human):
                allowed.append(move)
        finally:
            board.pop()
    return allowed


def _bill_lightning_mate_move(game, bill, board):
    """Bill'in şarjlı taşıyla anında mat eden hamleyi bulur (varsa)."""
    if not bill.get("lightning_square"):
        return None
    sq = chess.parse_square(bill["lightning_square"])
    piece = board.piece_at(sq)
    human = game["human_color"]
    if piece is None or piece.color == human:
        return None
    bill_color = not human
    for move in board.legal_moves:
        if move.from_square != sq:
            continue
        board.push(move)
        try:
            board.turn = human  # board.turn zaten insana geçti
            replies = human_legal_moves_for(board, bill, human)
            if not replies:
                in_check = board.is_check() or lightning_check(board, bill, human)
                if in_check:
                    return move
        finally:
            board.pop()
    return None


def human_legal_moves_for(board, bill, human):
    moves = list(board.legal_moves)
    if not bill or not bill.get("lightning_square"):
        return moves
    allowed = []
    for move in moves:
        board.push(move)
        try:
            if not lightning_check(board, bill, human):
                allowed.append(move)
        finally:
            board.pop()
    return allowed


def _bill_after_human_move(game, to_sq, moved_piece_type):
    bill = game["bill"]
    board = game["board"]
    human = game["human_color"]
    if bill.get("offer"):
        return
    legal = list(board.legal_moves)
    if not legal:
        # Şah mat / pat: normal oyun sonu kuralları işlesin.
        resolve_end(game)
        return
    # Oyun devam ederken Bill'in şahı dışında oynayabileceği hiçbir taşı kalmadıysa
    # renk değiştirme teklifi gelir (pat/beraberlik beklenmez).
    bill_king = board.king(not human)
    non_king_moves = [m for m in legal if m.from_square != bill_king]
    if not non_king_moves and not bill.get("no_moves_done"):
        bill["no_moves_done"] = True
        bill["offer"] = {"type": "no_moves", "square": None}
        bill_event(game, "offer_no_moves")
        return
    if board.is_check() and not bill.get("steal_done"):
        bill["steal_done"] = True
        bill["offer"] = {
            "type": "steal_check",
            "square": to_sq,
            "piece": moved_piece_type,
        }
        bill_event(game, "offer_steal", square=to_sq)
        return
    resolve_end(game)
    if not game["result"]:
        start_bot_think(game)


def _bill_after_bot_move(game, move):
    bill = game["bill"]
    board = game["board"]
    gave_check = board.is_check() or lightning_check(board, bill, game["human_color"])
    if gave_check and not bill.get("bill_check_done"):
        bill["bill_check_done"] = True
        piece = board.piece_at(move.to_square)
        is_knight = piece is not None and piece.piece_type == chess.KNIGHT
        if is_knight:
            bill["knight_double"] = True
            bill["knight_extra"] = chess.square_name(move.to_square)
        if resolve_end(game):
            bill["knight_extra"] = None
            return
        if not bill.get("lightning_offer_done"):
            bill["lightning_offer_done"] = True
            bill["offer"] = {
                "type": "lightning",
                "square": chess.square_name(move.to_square),
                "knight": is_knight,
            }
            bill_event(game, "offer_lightning", square=chess.square_name(move.to_square), knight=is_knight)
        return
    resolve_end(game)


# --------------------------------------------------------------------------
# Oyun kurma
# --------------------------------------------------------------------------

def new_game(mode, level=None, color="white", bot_id=None, rematch_handshake=False):
    board = chess.Board()
    game = {
        "id": uuid.uuid4().hex,
        "mode": mode,
        "board": board if mode != "mega" else None,
        "mega": mega.MegaBoard() if mode == "mega" else None,
        "human_color": None,
        "level": level,
        "opponent": None,
        "history": [],
        "result": None,
        "hint": None,
        "coach_result": None,
        "last_move": None,
        "card": None,
        "bill": None,
        "enhanced": None,
        "created": time.time(),
        "last_activity": time.time(),
        "bot_thinking": False,
        "think_token": 0,
    }

    if mode == "learn":
        level = int(level or 250)
        if level not in LEARN_LEVELS:
            level = 250
        human = chess.WHITE if color == "white" else chess.BLACK
        if color == "random":
            human = random.choice([chess.WHITE, chess.BLACK])
        info = effective_level(level)
        game["level"] = level
        game["human_color"] = human
        game["opponent"] = {
            "id": "learn",
            "name": info["name"],
            "elo": info.get("elo", level),
            "avatar": info["avatar"],
            "tag": info["tag"],
            "taunts": [info["tag"] + ". Hazır mısın?"],
            "cfg": dict(info["cfg"]),
            "is_bill": False,
        }
    elif mode == "bot":
        bot_id = bot_id if bot_id in BOTS else "insan"
        info = effective_bot(bot_id)
        human = chess.WHITE if color == "white" else chess.BLACK
        if color == "random":
            human = random.choice([chess.WHITE, chess.BLACK])
        game["human_color"] = human
        opponent = {
            "id": bot_id,
            "name": info["name"],
            "elo": info["elo"],
            "avatar": info["avatar"],
            "tag": info["tag"],
            "taunts": info["taunts"],
            "cfg": dict(info.get("cfg", {})),
            "is_bill": bot_id == "bill",
        }
        if bot_id == "bill":
            secret = random.randint(2000, 2500)
            if ADMIN["elo_one"]:
                opponent["cfg"] = {"depth": 1, "random": 0.92, "spread": 900, "hash_mb": 64}
            else:
                base_cfg = {"depth": 4, "random": 0.02, "spread": 45} if secret < 2200 else {"depth": 5, "random": 0.008, "spread": 20}
                override = ADMIN["bot_overrides"].get("bill", {})
                for key in ("depth", "random", "spread"):
                    if key in override:
                        base_cfg[key] = override[key]
                # Bill: 1750+ ELO eşleşmesinde 256 MB, altında 128 MB hash.
                base_cfg["hash_mb"] = 256 if secret >= 1750 else 128
                opponent["cfg"] = base_cfg
            game["bill"] = {
                "secret_elo": secret,
                "revealed": None,
                "handshake": None,
                "pocket": False,
                "offer": None,
                "steal_done": False,
                "no_moves_done": False,
                "bill_check_done": False,
                "lightning_square": None,
                "lightning_offer_done": False,
                "knight_double": False,
                "knight_extra": None,
                "flipped": False,
                "stolen_square": None,
                "events": [],
                "event_seq": 0,
                "rematch_handshake": bool(rematch_handshake),
            }
            if rematch_handshake:
                bill_color = not human
                for sq in chess.SQUARES:
                    piece = board.piece_at(sq)
                    if piece and piece.color == bill_color and piece.piece_type not in (chess.KING, chess.PAWN):
                        board.set_piece_at(sq, chess.Piece(chess.QUEEN, bill_color))
        game["opponent"] = opponent
    elif mode == "enhanced":
        enh = enhanced.Enhanced()
        game["enhanced"] = enh
        game["board"] = enh.board
        game["human_color"] = None
        game["opponent"] = {
            "id": "enhanced",
            "name": "Güçlendirilmiş Satranç",
            "elo": None,
            "avatar": "✨",
            "tag": "Her 5 hamlede bir öge kazan",
            "taunts": [],
            "cfg": {},
            "is_bill": False,
        }
    elif mode == "card":
        game["card"] = {
            "mover": chess.WHITE,
            "remaining": 0,
            "drawn": False,
            "last": None,
            "log": [],
        }
    # mode == "classic" / "mega": iki kişi, sıra tahtada

    with LOCK:
        GAMES[game["id"]] = game
        STATS["games_created"] += 1
        if len(GAMES) > MAX_GAMES:
            oldest = sorted(GAMES, key=lambda k: GAMES[k]["created"])[:50]
            for key in oldest:
                GAMES.pop(key, None)

        if game["human_color"] is not None:
            if game["mode"] == "learn" and board.turn == game["human_color"]:
                refresh_hint(game)
            elif board.turn != game["human_color"]:
                start_bot_think(game)
        if game["mode"] in ("classic", "mega"):
            pass
    return game


def get_game(game_id):
    return GAMES.get(game_id)


# --------------------------------------------------------------------------
# Bot maçlarında hareketsizlik: 50. dakikada uyarı, 60. dakikada kapatma
# --------------------------------------------------------------------------

def _touch_activity(game):
    """Bot maçında insan bir eylem yaptığında son hareket zamanını güncelle."""
    if game and game.get("human_color") is not None and not game.get("result"):
        game["last_activity"] = time.time()


def _inactive_info(game):
    if not game or game["mode"] not in INACTIVE_MODES or game.get("result") or game.get("human_color") is None:
        return None
    last = game.get("last_activity") or game.get("created") or time.time()
    return {
        "warn_at": int(last + INACTIVITY_WARN_SECONDS),
        "close_at": int(last + INACTIVITY_CLOSE_SECONDS),
        "server_time": int(time.time()),
    }


def _close_inactive(game, now=None):
    if not game or game.get("result"):
        return False
    now = now or time.time()
    if now - (game.get("last_activity") or game.get("created") or now) < INACTIVITY_CLOSE_SECONDS:
        return False
    game["think_token"] = game.get("think_token", 0) + 1
    game["bot_thinking"] = False
    if game.get("bill"):
        game["bill"]["offer"] = None
    game["result"] = build_result(game, None, "inactive")
    return True


def _maybe_close_inactive(game, now=None):
    if not game or game["mode"] not in INACTIVE_MODES or game.get("result"):
        return False
    return _close_inactive(game, now)


_REAPER_LOCK = threading.Lock()
_REAPER_STARTED = False


def ensure_reaper():
    """Hareketsizlik temizleyicisini bir kez başlatır (python app.py veya gunicorn)."""
    global _REAPER_STARTED
    with _REAPER_LOCK:
        if _REAPER_STARTED:
            return
        _REAPER_STARTED = True
    threading.Thread(target=_inactivity_reaper, daemon=True).start()
    # Stockfish programını arka planda hazırla (yoksa indirir).
    threading.Thread(target=sf.ensure, kwargs={"log": _sf_log}, daemon=True).start()


def _sf_log(message):
    print(message, flush=True)


def choose_bot_move(board, cfg, elo=None, log=None):
    """Bot hamlesi: önce Stockfish, olmazsa kendi motorumuz."""
    say = log if log else (lambda _m: None)
    move = sf.choose_move(board, cfg, elo=elo, log=say)
    if move is not None:
        return move
    return engine.choose_move(board, cfg, log=log)


def _inactivity_reaper():
    """Arka planda her 15 saniyede hareketsiz bot maçlarını kapatır."""
    while True:
        time.sleep(15)
        now = time.time()
        with LOCK:
            for game in list(GAMES.values()):
                try:
                    _maybe_close_inactive(game, now)
                except Exception:
                    pass


def refresh_hint(game):
    if game["mode"] != "learn" or game["result"] or game["opponent"] is None:
        game["hint"] = None
        return
    board = game["board"]
    human = game["human_color"]
    if board.turn != human:
        game["hint"] = None
        return
    game["hint"] = engine.hint(board, human, depth=2, budget=0.55)


# --------------------------------------------------------------------------
# Bot düşüncesi (arka planda, istemci durumu yoklar)
# --------------------------------------------------------------------------

def start_bot_think(game):
    if not game or game["result"] or game["human_color"] is None:
        return
    if game.get("mode") == "mega" or game["board"] is None:
        return
    bill = game.get("bill")
    if bill and bill.get("offer"):
        return
    human = game["human_color"]
    extra = bill.get("knight_extra") if bill else None
    if extra is None and game["board"].turn == human:
        return
    if game.get("bot_thinking"):
        return
    game["think_token"] = game.get("think_token", 0) + 1
    token = game["think_token"]
    game["bot_thinking"] = True
    threading.Thread(target=_bot_worker, args=(game["id"], token), daemon=True).start()


def _bot_worker(game_id, token):
    try:
        _bot_worker_loop(game_id, token)
    except Exception as exc:  # pragma: no cover - güvenlik ağı
        print(f"[Bot] Beklenmeyen hata: {exc}", flush=True)
        with LOCK:
            game = GAMES.get(game_id)
            if game and game.get("think_token") == token:
                game["bot_thinking"] = False


def _bot_worker_loop(game_id, token):
    while True:
        with LOCK:
            game = GAMES.get(game_id)
            if not game or game.get("think_token") != token or game["result"]:
                return
            if not game.get("bot_thinking"):
                return
            bill = game.get("bill")
            if bill and bill.get("offer"):
                game["bot_thinking"] = False
                return
            human = game["human_color"]
            if human is None or game["board"] is None:
                game["bot_thinking"] = False
                return
            board = game["board"].copy()
            opponent = game["opponent"]
            cfg = dict(opponent.get("cfg", {}))
            bill_color = not human
            knight_extra = bill.get("knight_extra") if bill else None
            if knight_extra:
                board.turn = bill_color
            elif board.turn == human:
                game["bot_thinking"] = False
                return
            bill_snapshot = dict(bill) if bill else None
        name = opponent.get("name", "Bot")

        def bot_log(message):
            print(f"[{name}] {message}", flush=True)

        move = None
        if knight_extra:
            from_sq = chess.parse_square(knight_extra)
            candidates = [m for m in board.legal_moves if m.from_square == from_sq]
            if candidates:
                best_val = -engine.INF
                for candidate in candidates:
                    board.push(candidate)
                    value = -engine.evaluate(board)
                    board.pop()
                    if value > best_val:
                        best_val = value
                        move = candidate
                bot_log(f"At iki kez üst üste: {board.san(move)}")
        if move is None and bill_snapshot and bill_snapshot.get("lightning_square"):
            lm = _bill_lightning_mate_move(
                {"human_color": human, "bill": bill_snapshot}, bill_snapshot, board
            )
            if lm is not None:
                move = lm
                bot_log(f"Yıldırım şahı hamlesi: {board.san(move)}")
        if move is None:
            move = choose_bot_move(board, cfg, elo=opponent.get("elo"), log=bot_log)
        if move is None:
            with LOCK:
                game = GAMES.get(game_id)
                if game and game.get("think_token") == token:
                    game["bot_thinking"] = False
            return

        with LOCK:
            game = GAMES.get(game_id)
            if not game or game.get("think_token") != token or game["result"]:
                return
            if game.get("bot_thinking") is not True:
                return
            bill = game.get("bill")
            if bill and bill.get("offer"):
                game["bot_thinking"] = False
                return
            board = game["board"]
            if bill and bill.get("knight_extra"):
                board.turn = not game["human_color"]
            if board.turn == game["human_color"]:
                game["bot_thinking"] = False
                return
            try:
                san = board.san(move)
            except Exception:
                game["bot_thinking"] = False
                return
            board.push(move)
            game["history"].append({"color": color_name(not board.turn), "san": san})
            game["last_move"] = [chess.square_name(move.from_square), chess.square_name(move.to_square)]
            opp = game["opponent"]
            if opp.get("taunts"):
                opp["quote"] = random.choice(opp["taunts"])
            bot_log(f"Oynadığı hamle: {san}")
            STATS["bot_moves"] += 1
            if bill:
                bill["knight_extra"] = None
                if bill.get("lightning_square") == chess.square_name(move.from_square):
                    bill["lightning_square"] = chess.square_name(move.to_square)
                sync_lightning(game)
                _bill_after_bot_move(game, move)
            else:
                resolve_end(game)
            if game["result"] or (bill and bill.get("offer")):
                game["bot_thinking"] = False
                return
            if bill and bill.get("knight_extra"):
                continue
            game["bot_thinking"] = False
            if game["mode"] == "learn":
                refresh_hint(game)
            return


# --------------------------------------------------------------------------
# Oyun sonu
# --------------------------------------------------------------------------

def resolve_end(game, forced_winner=None):
    """Oyun bittiyse sonucu yaz. Döndürür: sonuç var mı."""
    board = game["board"]
    bill = game.get("bill")
    if forced_winner is not None:
        winner = forced_winner
        reason = "king_hunt"
    elif bill:
        human = game["human_color"]
        if board.turn == human:
            legal = human_legal_moves(game)
            in_check = board.is_check() or lightning_check(board, bill, human)
            if not legal:
                if in_check:
                    winner = not board.turn
                    reason = "lightning_mate" if lightning_check(board, bill, human) else "checkmate"
                else:
                    winner = None
                    reason = "stalemate"
            elif board.is_insufficient_material():
                winner = None
                reason = "material"
            elif board.is_fifty_moves():
                winner = None
                reason = "fifty"
            elif getattr(board, "is_fivefold_repetition", lambda: False)():
                winner = None
                reason = "fivefold"
            elif getattr(board, "is_seventyfive_moves", lambda: False)():
                winner = None
                reason = "seventyfive"
            else:
                return False
        else:
            if board.is_checkmate():
                winner = not board.turn
                reason = "checkmate"
            elif board.is_stalemate():
                winner = None
                reason = "stalemate"
            elif board.is_insufficient_material():
                winner = None
                reason = "material"
            elif board.is_fifty_moves():
                winner = None
                reason = "fifty"
            elif getattr(board, "is_fivefold_repetition", lambda: False)():
                winner = None
                reason = "fivefold"
            elif getattr(board, "is_seventyfive_moves", lambda: False)():
                winner = None
                reason = "seventyfive"
            else:
                return False
    elif board.is_checkmate():
        winner = not board.turn
        reason = "checkmate"
    elif board.is_stalemate():
        winner = None
        reason = "stalemate"
    elif board.is_insufficient_material():
        winner = None
        reason = "material"
    elif board.is_fifty_moves():
        winner = None
        reason = "fifty"
    elif getattr(board, "is_fivefold_repetition", lambda: False)():
        winner = None
        reason = "fivefold"
    elif getattr(board, "is_seventyfive_moves", lambda: False)():
        winner = None
        reason = "seventyfive"
    else:
        return False
    game["result"] = build_result(game, winner, reason)
    if bill and game["result"].get("pending") and not bill.get("offer"):
        bill["offer"] = {"type": "draw", "square": None}
    return True


def build_result(game, winner, reason):
    human = game["human_color"]
    mode = game["mode"]
    opponent = game["opponent"] or {}
    human_won = human is not None and winner is not None and winner == human
    bill = game["bill"]

    reasons = {
        "checkmate": "Şah mat.",
        "stalemate": "Pat! Hamle yok ama şah tehdit altında değil.",
        "material": "Yetersiz materyal. Kimse mat edemez.",
        "fifty": "50 hamle kuralı doldu.",
        "seventyfive": "75 hamle kuralı doldu. Kimse taş alamadı ve piyon oynayamadı.",
        "fivefold": "Aynı pozisyon art arda 5 kez tekrarlandı.",
        "deus_vult": "Deus Vult! Şah tehdidi anında mattır.",
        "guard_king": "Koruma, gözleri iyi görmediği için şahı yedi.",
        "king_slain": "Şah alındı! Oyun biter.",
        "king_hunt": "Şah avlandı! Kartlı satrançta kurallar acımasız.",
        "resign": "Terk edildi.",
        "bill_cheat": "Bill el sıkıştı. Sonra kuralları yeniden yazdı.",
        "lightning_mate": "Yıldırım şahı! Şarjlı taş engellenemedi ve şahı deldi.",
        "bill_flip": "Bill el sıkıştı ve taşların rengini değiştirdi.",
        "inactive": "1 saat boyunca hamle yapılmadığı için maç kapatıldı.",
    }
    result = {
        "winner": "draw" if winner is None else color_name(winner),
        "outcome": None,
        "reason": reasons.get(reason, "Oyun bitti."),
        "title": "",
        "text": "",
        "effect": "draw",
        "draw_kind": None,
        "reason_key": reason,
        "bill_elo": None,
        "graduation": False,
        "pending": False,
        "rematch": False,
        "moves": len(game["history"]),
    }

    if reason == "inactive":
        result["title"] = "Maç kapatıldı."
        result["text"] = "1 saat boyunca hamle gelmedi. Oyun otomatik olarak kapatıldı."
        result["effect"] = "inactive"
        result["outcome"] = "draw"
        result["draw_kind"] = None
        result["pending"] = False
        result["rematch"] = False
        return result

    if winner is None:
        result["outcome"] = "draw"
        result["draw_kind"] = {
            "stalemate": "stalemate",
            "material": "material",
            "fivefold": "fivefold",
            "seventyfive": "seventyfive",
            "fifty": "seventyfive",
        }.get(reason)
    elif human is None:
        result["outcome"] = "white_win" if winner == chess.WHITE else "black_win"
    else:
        result["outcome"] = "win" if human_won else "loss"

    if mode == "learn":
        level = game["level"]
        if winner is None:
            result["title"] = "Berabere."
            result["text"] = "Ron: “Beraberlik de bir sonuç. Ama bir sonraki maçta bitirici ol.”"
            result["effect"] = "draw"
        elif human_won:
            result["title"] = f"Seviye {level} devrildi!"
            result["text"] = random.choice([
                "Ron: “İşte bu! Bu hamleler bir ustanın hamleleri.”",
                "Ron: “Gördün mü? Sadece taşları değil, tahtayı da düşünüyorsun.”",
                "Ron: “Kutlama yok. Analiz var. Ama... tamam, biraz kutlama var.”",
            ])
            result["effect"] = "win"
        else:
            result["title"] = "Bu sefer olmadı."
            result["text"] = "Ron: “Kaybetmek, hatalarını bedava öğrenmektir. Tekrar dene.”"
            result["effect"] = "loss"
        if level == 1000:
            result["graduation"] = True
            result["text"] += " Artık pratikler ve deneyimle gelişebilirsin."
    elif mode == "bot":
        if bill:
            result["bill_elo"] = bill["secret_elo"]
            bill["revealed"] = bill["secret_elo"]
        if winner is None:
            result["title"] = "Berabere."
            result["outcome"] = "draw"
            if bill:
                result["text"] = "Bill başını yana eğdi: “Berabere. Yazık. El sıkışalım mı?”"
                result["effect"] = "handshake"
                result["pending"] = True
                bill["handshake"] = "pending"
            else:
                result["text"] = f"{opponent.get('name')} omuz silkti: “Berabere.”"
                result["effect"] = "draw"
        elif human_won:
            result["title"] = "Kazandın!"
            result["effect"] = "win"
            if bill:
                result["title"] = "Bill Cipher yenildi!"
                result["text"] = "Bill: “Bu... imkânsız. MOLEKÜLLERİM!” Tahta dağılıyor."
                result["effect"] = "bill_defeated"
                result["rematch"] = True
            else:
                result["text"] = f"{opponent.get('name')} taşları toplarken homurdanıyor."
        else:
            result["title"] = "Kaybettin."
            result["effect"] = "loss"
            if bill:
                result["title"] = "Bill Cipher kazandı."
                if reason == "lightning_mate":
                    result["text"] = "Bill: “Yıldırım şahı! Taşı delip geçti. Sana şans tanımıştım.”"
                    result["effect"] = "lightning_mate"
                else:
                    result["text"] = "Bill şahını taşa çevirdi ve cebine attı. “Hatıra olarak saklayacağım.”"
                    result["effect"] = "king_stone"
                bill["pocket"] = True
            else:
                result["text"] = f"{opponent.get('name')} kazandı. Bir dahaki sefere."
    else:
        if winner is None:
            result["title"] = "Berabere."
            result["text"] = "İki taraf da gülümsüyor. Bu iyi bir maçtı."
        else:
            side = "Beyaz" if winner == chess.WHITE else "Siyah"
            result["title"] = f"{side} kazandı!"
            result["text"] = "Tahtayı düzeltin. Yeni maç sizi bekliyor."
        result["effect"] = "win" if winner is not None else "draw"

    return result


# --------------------------------------------------------------------------
# Hamle uygulama
# --------------------------------------------------------------------------

def apply_move(game, from_sq, to_sq, promotion="q", allowed=None):
    board = game["board"]
    try:
        move = chess.Move.from_uci(str(from_sq) + str(to_sq) + (promotion or ""))
    except ValueError:
        return False, "Geçersiz hamle."
    legal = list(board.legal_moves) if allowed is None else allowed
    if move not in legal:
        try:
            plain = chess.Move.from_uci(str(from_sq) + str(to_sq))
        except ValueError:
            return False, "Geçersiz hamle."
        if plain in legal:
            move = plain
        else:
            if allowed is not None:
                return False, "Yıldırım şahı engellenemez! Şahını kaçır ya da şarjlı taşı al."
            return False, "Bu hamle yasal değil."
    san = board.san(move)
    board.push(move)
    game["history"].append({"color": color_name(opposite(board.turn)), "san": san})
    game["last_move"] = [chess.square_name(move.from_square), chess.square_name(move.to_square)]
    STATS["moves"] += 1
    return True, san


def coach_feedback(game, san, board_after):
    """Ron'un son hamle için 10 üzerinden puanı ve yorumu."""
    hint = game["hint"]
    if not hint:
        game["coach_result"] = None
        return
    before = max(-1000, min(1000, hint.get("score") or 0))
    try:
        _, opp_score = engine.search(board_after, depth=2, budget=0.4)
        after = max(-1000, min(1000, -opp_score))
    except Exception:
        after = before
    loss = max(0, before - after)
    if hint.get("best_san") == san:
        points = 10
    else:
        points = int(round(10 - loss / 65.0))
        points = max(0, min(10, points))

    comments = {
        10: [
            "Mükemmel! Motorun ilk tercihiyle aynı hamleyi oynadın.",
            "Kusursuz. Bu hamleyi çerçeveletip duvara asabiliriz.",
            "Tam isabet! Tahtadaki her şeyi görüyorsun.",
        ],
        9: ["Çok iyi. Neredeyse kusursuz.", "Harika hamle. Rakibin işi zor."],
        8: ["İyi hamle. Küçük bir farkla en iyisini kaçırdın.", "Sağlam. Bu yönde devam et."],
        7: ["Fena değil. Ama daha iyisi vardı.", "İdare eder. Gözünü merkeze çevir."],
        6: ["Kabul edilebilir. Rakip bundan hoşlanmayacak, ben de pek değil.", "Orta karar. Biraz daha düşünmelisin."],
        5: ["Yarı yarıya. Bu hamle bir şey kazandırmıyor.", "Eh. Kaybetmiyorsun ama kazanmıyorsun da."],
        4: ["Bu hamleyle biraz toprak kaybettin.", "Hmm. Taşların yerinden memnun değil."],
        3: ["Dikkat! Rakip bunu cezalandırabilir.", "Bu hamleyi geri almak isterdim."],
        2: ["Oyy. Bu hamle bize pahalıya patlayabilir.", "Ron gözlerini kapattı. Bu iyi bir işaret değil."],
        1: ["Neredeyse felaket. Taşı kurtaralım.", "Bu hamleyi gördüğümde çayımı döktüm."],
        0: ["Felaket! Ama panik yok. Öğreniyoruz.", "Ron: “Bunu not defterime yazmayacağım. Kimse görmesin.”"],
    }[points]
    comment = random.choice(comments)
    if points <= 6 and hint.get("best_san"):
        comment += f" Ron'un önerisi: {hint['best_san']}."
    if points <= 4 and hint.get("attacked"):
        threat = hint["attacked"][0]
        comment += f" {threat['name']} ({threat['sq']}) tehdit altında."

    game["coach_result"] = {
        "points": points,
        "comment": comment,
        "played": san,
        "best_san": hint.get("best_san"),
        "best_from": hint.get("best_from"),
        "best_to": hint.get("best_to"),
        "attacked": hint.get("attacked") or [],
        "opportunities": hint.get("opportunities") or [],
        "in_check": hint.get("in_check", False),
    }
    game["hint"] = None


# --------------------------------------------------------------------------
# Serileştirme
# --------------------------------------------------------------------------

def serialize_mega(game):
    board = game["mega"]
    turn_name = "white" if board.turn == "w" else "black"
    legal = {}
    if not game["result"]:
        for move in board.legal_moves():
            src = mega.square_name(move[0], move[1])
            dst = mega.square_name(move[2], move[3])
            legal.setdefault(src, [])
            if dst not in legal[src]:
                legal[src].append(dst)
    check = None
    if not game["result"] and board.in_check(board.turn):
        king = board.find_king(board.turn)
        if king:
            check = mega.square_name(king[0], king[1])
    if game["result"]:
        status = game["result"]["title"]
    else:
        status = f"Sıra: {'Beyaz' if turn_name == 'white' else 'Siyah'}"
        if check:
            status += " — ŞAH!"
    return {
        "id": game["id"],
        "mode": "mega",
        "size": 16,
        "level": None,
        "orientation": "white",
        "human_color": None,
        "turn": turn_name,
        "fen": None,
        "squares": board.squares(),
        "legal": legal,
        "last_move": game["last_move"],
        "check": check,
        "history": game["history"][-120:],
        "status": status,
        "result": game["result"],
        "coach": None,
        "card": None,
        "captured": board.captured(),
        "opponent": None,
        "bill": None,
        "lightning_check": False,
        "bot_thinking": False,
        "can_undo": bool(board.stack) and not game["result"],
    }


def serialize_enhanced(game):
    enh = game["enhanced"]
    board = enh.board
    pub = enh.public()
    squares = {}
    for square in chess.SQUARES:
        piece = board.piece_at(square)
        if piece is not None:
            squares[chess.square_name(square)] = {
                "t": piece.symbol().lower(),
                "c": "w" if piece.color == chess.WHITE else "b",
            }
    for color_key in ("w", "b"):
        for gsq in enh.guards[color_key]:
            squares[gsq] = {"t": "g", "c": color_key}
        for cl in enh.clones[color_key]:
            squares[cl["sq"]] = {"t": cl["kind"], "c": color_key, "clone": True}
    legal = {}
    if not game["result"] and not enh.result:
        legal = enh.legal_map()
    turn_name = "white" if enh.turn == "w" else "black"
    check = None
    if not game["result"] and pub["in_check"]:
        king = board.king(enhanced._bc(enh.turn))
        if king is not None:
            check = chess.square_name(king)
    if game["result"]:
        status = game["result"]["title"]
    else:
        status = f"Sıra: {'Beyaz' if turn_name == 'white' else 'Siyah'}"
        if check:
            status += " — ŞAH!"
    return {
        "id": game["id"],
        "mode": "enhanced",
        "size": 8,
        "level": None,
        "orientation": "white",
        "human_color": None,
        "turn": turn_name,
        "fen": board.fen(),
        "squares": squares,
        "legal": legal,
        "last_move": game["last_move"],
        "check": check,
        "lightning_check": False,
        "history": game["history"][-120:],
        "status": status,
        "result": game["result"],
        "coach": None,
        "card": None,
        "captured": captured_by(board),
        "opponent": {
            "name": "Güçlendirilmiş Satranç",
            "elo": None,
            "avatar": "✨",
            "tag": "Her 5 hamlede bir öge kazan",
            "quote": None,
            "is_bill": False,
        },
        "bill": None,
        "enhanced": pub,
        "bot_thinking": False,
        "review": None,
        "can_undo": bool(enh.stack) and not game["result"],
    }


# --------------------------------------------------------------------------
# Maç sonu Stockfish analizi (öğren, bot ve klasik modlar)
# --------------------------------------------------------------------------

REVIEW_MODES = ("learn", "bot", "classic")


def _review_moves_for(game):
    """Maç bittiyse Stockfish analizini arka planda başlatır ve durumu döndürür."""
    if game["mode"] not in REVIEW_MODES:
        return None
    if not game.get("result"):
        return game.get("review")
    if "review" not in game:
        board = game["board"]
        moves = [m.uci() for m in board.move_stack]
        if not moves:
            game["review"] = {"status": "ready", "moves": [], "summary": None, "start_fen": chess.STARTING_FEN}
        else:
            game["review"] = {"status": "running", "moves": [], "summary": None}
            threading.Thread(target=_review_worker, args=(game["id"], moves), daemon=True).start()
    return game.get("review")


def _review_worker(game_id, moves):
    try:
        result = sf.analyse_game(None, moves, depth=7, movetime=90, log=lambda m: print("[Stockfish] " + m, flush=True))
    except Exception as exc:
        print(f"[Stockfish] Analiz hatası: {exc}", flush=True)
        result = None
    with LOCK:
        game = GAMES.get(game_id)
        if not game:
            return
        if result is None:
            game["review"] = {"status": "unavailable", "moves": [], "summary": None}
        else:
            result["status"] = "ready"
            game["review"] = result


def serialize(game):
    if game["mode"] == "mega":
        return serialize_mega(game)
    if game["mode"] == "enhanced":
        return serialize_enhanced(game)
    board = game["board"]
    human = game["human_color"]
    orientation = "black" if human is chess.BLACK else "white"
    pending = bool(game["result"] and game["result"].get("pending"))
    bill = game.get("bill")
    thinking = bool(game.get("bot_thinking"))
    offer = bill.get("offer") if bill else None

    squares = {}
    for square in chess.SQUARES:
        piece = board.piece_at(square)
        if piece is not None:
            squares[chess.square_name(square)] = {
                "t": piece.symbol().lower(),
                "c": "w" if piece.color == chess.WHITE else "b",
            }

    lightning = bool(bill and lightning_check(board, bill, human))
    if bill:
        sync_lightning(game)
    legal = {}
    if not game["result"]:
        if game["mode"] == "card":
            card = game["card"]
            can_move = card["drawn"] and card["remaining"] > 0
        elif human is not None:
            can_move = board.turn == human and not thinking and not offer
        else:
            can_move = True
        if can_move:
            if bill and bill.get("lightning_square"):
                moves = human_legal_moves(game)
            else:
                moves = list(board.legal_moves)
            for move in moves:
                src = chess.square_name(move.from_square)
                dst = chess.square_name(move.to_square)
                legal.setdefault(src, [])
                if dst not in legal[src]:
                    legal[src].append(dst)

    opponent = game["opponent"] or {}
    card = game["card"]
    if card is not None:
        card = {
            "mover": color_name(card["mover"]),
            "remaining": card["remaining"],
            "drawn": card["drawn"],
            "last": card["last"],
            "log": card["log"][-8:],
        }

    turn_name = color_name(board.turn)
    if game["result"]:
        status = game["result"]["title"]
    elif game["mode"] == "card":
        if card and card["drawn"] and card["remaining"] > 0:
            status = f"{'Beyaz' if turn_name == 'white' else 'Siyah'} oynuyor — kalan hamle: {card['remaining']}"
        else:
            status = f"Sıra: {'Beyaz' if turn_name == 'white' else 'Siyah'} — kart çek"
    elif game["mode"] == "classic":
        status = f"Sıra: {'Beyaz' if turn_name == 'white' else 'Siyah'}"
    elif thinking:
        status = "Rakip düşünüyor…"
    elif offer:
        status = "Bill elini uzatıyor…"
    elif board.turn == human:
        status = "Sıra sende" + (" — ŞAH!" if (board.is_check() or lightning) else "")
    else:
        status = "Rakip düşünüyor"

    coach = None
    if game["mode"] == "learn":
        coach = game["coach_result"] or {}
        hint = game["hint"] or {}
        coach = {
            "points": coach.get("points"),
            "comment": coach.get("comment"),
            "best_san": hint.get("best_san") or coach.get("best_san"),
            "best_from": hint.get("best_from") or coach.get("best_from"),
            "best_to": hint.get("best_to") or coach.get("best_to"),
            "attacked": hint.get("attacked", coach.get("attacked", [])),
            "opportunities": hint.get("opportunities", coach.get("opportunities", [])),
            "in_check": hint.get("in_check", coach.get("in_check", False)),
            "eval": round((hint.get("score") or 0) / 100.0, 1) if hint else None,
            "greeting": not game["history"] and not game["coach_result"],
        }

    check_sq = None
    if not game["result"] and (board.is_check() or lightning):
        king = board.king(board.turn)
        if king is not None:
            check_sq = chess.square_name(king)

    bill_state = None
    if bill:
        bill_state = {
            "revealed": bill["revealed"],
            "handshake": bill["handshake"],
            "pocket": bill["pocket"],
            "display_elo": bill["revealed"] or "???",
            "offer": bill.get("offer"),
            "lightning_square": bill.get("lightning_square"),
            "knight_double": bill.get("knight_double"),
            "flipped": bill.get("flipped"),
            "stolen_square": bill.get("stolen_square"),
            "events": bill["events"][-20:],
        }

    return {
        "id": game["id"],
        "mode": game["mode"],
        "size": 8,
        "level": game["level"],
        "orientation": orientation,
        "human_color": None if human is None else color_name(human),
        "turn": turn_name,
        "fen": board.fen(),
        "squares": squares,
        "legal": legal,
        "last_move": game["last_move"],
        "check": check_sq,
        "lightning_check": lightning,
        "history": game["history"][-120:],
        "status": status,
        "result": game["result"],
        "coach": coach,
        "card": card,
        "captured": captured_by(board),
        "opponent": {
            "name": opponent.get("name"),
            "elo": opponent.get("elo"),
            "avatar": opponent.get("avatar"),
            "tag": opponent.get("tag"),
            "quote": opponent.get("quote"),
            "is_bill": bool(opponent.get("is_bill")),
        } if opponent else None,
        "bill": bill_state,
        "bot_thinking": thinking,
        "review": _review_moves_for(game),
        "inactive": _inactive_info(game),
        "can_undo": not pending and not thinking and game["mode"] != "card" and bool(game["history"]),
    }


# --------------------------------------------------------------------------
# Sayfalar
# --------------------------------------------------------------------------

def _count_visit(resp):
    """Her tarayıcı oturumunu bir ziyaretçi olarak say (çerezle)."""
    if not request.cookies.get("ks_visited"):
        with LOCK:
            STATS["visits"] += 1
        resp.set_cookie("ks_visited", "1", max_age=180 * 24 * 3600, samesite="Lax", path="/")
    return resp


@app.route("/")
def index():
    return _count_visit(make_response(render_template("index.html")))


@app.route("/oyun")
def game_page():
    return _count_visit(make_response(render_template("board.html")))


@app.route("/admin")
def admin_page():
    return render_template("admin.html")


@app.route("/soc")
def soc_page():
    return render_template("soc.html")


# --------------------------------------------------------------------------
# Firewall / IP ban
# --------------------------------------------------------------------------

BOT_KEYWORDS = ("bot", "spider", "crawl", "scrap", "slurp")


def client_ip():
    # Cloudflare tüneli gerçek ziyaretçinin IP'sini bu başlıkta gönderir.
    cf = (request.headers.get("CF-Connecting-IP", "") or "").strip()
    if cf:
        return cf
    fwd = request.headers.get("X-Forwarded-For", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.remote_addr or ""


def client_country():
    """Cloudflare'in gönderdiği ülke kodu (yoksa boş)."""
    cc = (request.headers.get("CF-IPCountry", "") or "").strip().upper()
    if len(cc) != 2 or cc in ("XX", "T1"):
        return ""
    return cc


def detect_os(user_agent):
    u = (user_agent or "").lower()
    if any(k in u for k in ("iphone", "ipad", "ipod")) or "cpu os" in u:
        return "iOS"
    if "android" in u:
        return "Android"
    if "windows" in u:
        return "Windows"
    if "linux" in u or "x11" in u:
        return "Linux"
    return ""


def match_bot_rule(user_agent, rules):
    u = (user_agent or "").lower()
    if not u:
        return None
    for key in rules:
        k = key.lower()
        if k == "tor":
            if "torbrowser" in u or "tor browser" in u:
                return key
            continue
        if k == "diğer bot":
            if any(word in u for word in BOT_KEYWORDS):
                return key
            continue
        if k in u:
            return key
    return None


# --------------------------------------------------------------------------
# Trafik izleme, yavaşlatma ve şüpheli IP tahmini (SoC paneli)
# --------------------------------------------------------------------------

REQUEST_LOG = deque(maxlen=150)
IP_STATS = {}
TRAFFIC_LOCK = threading.RLock()
SOC = {
    "slow_ips": {},        # ip (veya "*") -> gecikme saniyesi
    "slow_countries": {},  # ülke kodu (veya "*") -> gecikme saniyesi
    "logs": [],            # SoC işlem kayıtları
}
SUSPICIOUS_MARKERS = (
    ".php", "wp-", "wp-admin", "phpmyadmin", "/.env", "/.git", "/etc/passwd",
    "../", "cgi-bin", "xmlrpc", "/shell", "eval(", "union select", "sqlmap",
)


def _slow_delay_for(ip, country):
    delay = 0.0
    with TRAFFIC_LOCK:
        for key in (ip, "*"):
            if key in SOC["slow_ips"]:
                delay = max(delay, float(SOC["slow_ips"][key]))
        for key in (country, "*"):
            if key and key in SOC["slow_countries"]:
                delay = max(delay, float(SOC["slow_countries"][key]))
    return delay


@app.before_request
def ks_traffic_before():
    g._ks_start = time.time()
    ip = client_ip() or "?"
    country = client_country()
    delay = _slow_delay_for(ip, country)
    if delay > 0:
        time.sleep(min(5.0, max(0.0, delay)))


@app.after_request
def ks_traffic_after(resp):
    start = getattr(g, "_ks_start", None)
    if start is None:
        return resp
    now = time.time()
    ip = client_ip() or "?"
    path = request.path[:160]
    ua = request.headers.get("User-Agent", "")
    country = client_country()
    os_name = detect_os(ua) or ""
    browser = detect_browser(ua)
    status = resp.status_code
    low_path = path.lower()
    bad_path = any(marker in low_path for marker in SUSPICIOUS_MARKERS)
    with TRAFFIC_LOCK:
        REQUEST_LOG.append({
            "time": int(now), "ip": ip, "method": request.method, "path": path,
            "status": status, "country": country, "os": os_name, "browser": browser,
            "ms": int((now - start) * 1000),
        })
        st = IP_STATS.get(ip)
        if st is None:
            st = {
                "first": now, "total": 0, "hits": deque(), "notfound": 0,
                "authfail": 0, "bad_paths": 0, "firewall": 0,
                "last_path": "", "bad_path": "", "last": now, "country": "", "os": "", "browser": "",
            }
            IP_STATS[ip] = st
        st["total"] += 1
        st["last"] = now
        st["last_path"] = path
        st["hits"].append(now)
        while st["hits"] and st["hits"][0] < now - 60:
            st["hits"].popleft()
        if status == 404:
            st["notfound"] += 1
        if status == 401:
            st["authfail"] += 1
        if bad_path:
            st["bad_paths"] += 1
            st["bad_path"] = path
        if status == 403 and (path.startswith("/api/") or path == "/blocked"):
            st["firewall"] += 1
        if country:
            st["country"] = country
        if os_name:
            st["os"] = os_name
        if browser:
            st["browser"] = browser
    return resp


def _suspicious_ips():
    """Tahmini şüpheli IP listesi: hız, hatalı yol, başarısız giriş, 404, firewall."""
    now = time.time()
    items = []
    with TRAFFIC_LOCK:
        snapshot = [(ip, st, sum(1 for t in st["hits"] if t >= now - 60)) for ip, st in IP_STATS.items()]
    for ip, st, hits in snapshot:
        score = 0
        reasons = []
        if hits >= 120:
            score += 60
            reasons.append(f"Aşırı istek: 1 dakikada {hits} istek (DDoS/DoS olasılığı)")
        elif hits >= 60:
            score += 35
            reasons.append(f"Yüksek istek hızı: 1 dakikada {hits} istek (DoS olasılığı)")
        elif hits >= 25:
            score += 15
            reasons.append(f"Normalin üstünde istek: 1 dakikada {hits}")
        if st["bad_paths"]:
            score += min(45, 15 * st["bad_paths"])
            reasons.append(f"Şüpheli yol denemesi x{st['bad_paths']}: {st.get('bad_path') or st['last_path']}")
        if st["authfail"] >= 3:
            score += min(40, 10 * min(st["authfail"], 5))
            reasons.append(f"Başarısız giriş denemesi x{st['authfail']} (kaba kuvvet olasılığı)")
        if st["notfound"] >= 10:
            score += 15
            reasons.append(f"Çok sayıda bulunamayan yol x{st['notfound']} (tarama olasılığı)")
        if st["firewall"]:
            score += min(20, 5 * st["firewall"])
            reasons.append(f"Firewall tarafından engellendi x{st['firewall']}")
        if score < 10:
            continue
        level = "yüksek" if score >= 60 else ("orta" if score >= 30 else "düşük")
        items.append({
            "ip": ip, "score": score, "level": level, "reasons": reasons,
            "hits_1m": hits, "total": st["total"], "last": int(st["last"]),
            "last_path": st["last_path"], "country": st["country"],
            "os": st["os"], "browser": st["browser"],
        })
    items.sort(key=lambda x: (-x["score"], -x["last"]))
    return items[:20]


def _soc_log(who, action, detail):
    with TRAFFIC_LOCK:
        SOC["logs"].append({"time": int(time.time()), "who": who, "action": action, "detail": detail})
        SOC["logs"] = SOC["logs"][-100:]


@app.before_request
def firewall_gate():
    path = request.path
    if path.startswith("/static") or path == "/admin" or path.startswith("/api/admin") or path == "/blocked" or path == "/soc" or path.startswith("/api/soc"):
        return None
    fw = ADMIN.get("firewall")
    if not fw or not fw.get("enabled", True):
        return None
    ip = client_ip()
    ua = request.headers.get("User-Agent", "")
    os_name = detect_os(ua)
    bot_name = match_bot_rule(ua, fw["bots"])
    reason = None
    rule = None
    if ip and ip in fw["ips"]:
        reason = fw["ips"][ip]
        rule = "IP " + ip
    elif os_name and os_name in fw["os"]:
        reason = fw["os"][os_name]
        rule = "İşletim sistemi: " + os_name
    elif bot_name:
        reason = fw["bots"][bot_name]
        rule = "Tarayıcı: " + bot_name
    if reason is None:
        return None
    with LOCK:
        fw["blocked"].append({
            "time": int(time.time()),
            "ip": ip,
            "os": os_name or "?",
            "bot": bot_name or "-",
            "rule": rule,
            "reason": reason,
            "path": path,
        })
        fw["blocked"] = fw["blocked"][-30:]
    if path.startswith("/api/"):
        return jsonify({"ok": False, "error": "Erişim engellendi: " + reason}), 403
    return render_template("blocked.html", reason=reason, rule=rule, ip=ip), 403


def firewall_public():
    fw = ADMIN["firewall"]
    return {
        "enabled": bool(fw.get("enabled", True)),
        "ips": dict(fw["ips"]),
        "os": dict(fw["os"]),
        "bots": dict(fw["bots"]),
        "blocked": list(fw.get("blocked", []))[-30:],
        "os_choices": ["iOS", "Android", "Linux", "Windows"],
        "bot_choices": [
            "Googlebot", "Bingbot", "Yandex", "DuckDuckBot", "Baiduspider", "AhrefsBot",
            "SemrushBot", "Applebot", "TOR", "crt.sh", "curl", "wget", "Python", "Headless",
            "Diğer bot",
        ],
    }


# --------------------------------------------------------------------------
# Hesaplar (accounts.json içinde saklanır)
# --------------------------------------------------------------------------

ACCOUNTS_FILE = os.path.join(BASE_DIR, "accounts.json")
ACCOUNTS = {"accounts": {}, "sessions": {}, "blocked_emails": {}}
ACCOUNTS_LOCK = threading.RLock()


def _load_accounts():
    try:
        with open(ACCOUNTS_FILE, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except Exception:
        raw = {}
    accs = raw.get("accounts") if isinstance(raw, dict) else None
    sessions = raw.get("sessions") if isinstance(raw, dict) else None
    if isinstance(accs, dict):
        for acc in accs.values():
            if isinstance(acc, dict) and acc.get("id"):
                acc.setdefault("ips", [])
                acc.setdefault("os", [])
                acc.setdefault("browsers", [])
                acc.setdefault("history", [])
    else:
        accs = {}
    if isinstance(sessions, dict):
        now = time.time()
        sessions = {k: v for k, v in sessions.items() if isinstance(v, dict) and v.get("expires", 0) > now}
    else:
        sessions = {}
    blocked = raw.get("blocked_emails") if isinstance(raw, dict) else None
    ACCOUNTS["accounts"] = accs
    ACCOUNTS["sessions"] = sessions
    ACCOUNTS["blocked_emails"] = blocked if isinstance(blocked, dict) else {}


def _save_accounts():
    try:
        tmp = ACCOUNTS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(ACCOUNTS, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, ACCOUNTS_FILE)
    except Exception:
        pass


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 120000).hex()
    return salt, digest


def verify_password(password, salt, digest):
    try:
        _, check = hash_password(password, salt)
    except Exception:
        return False
    return secrets.compare_digest(check, str(digest))


def detect_browser(user_agent):
    u = (user_agent or "").lower()
    if not u:
        return "Bilinmeyen"
    if "edg/" in u or "edga/" in u or "edgios/" in u:
        return "Edge"
    if "opr/" in u or "opera" in u:
        return "Opera"
    if "samsungbrowser" in u:
        return "Samsung Internet"
    if "firefox/" in u or "fxios" in u:
        return "Firefox"
    if "chrome/" in u or "crios" in u or "chromium" in u:
        return "Chrome"
    if "safari/" in u:
        return "Safari"
    if "msie" in u or "trident" in u:
        return "Internet Explorer"
    if "curl" in u:
        return "curl"
    if "wget" in u:
        return "wget"
    if "python" in u:
        return "Python"
    return "Diğer"


def _remember_in(lst, value, limit=25):
    if value and value not in lst:
        lst.insert(0, value)
        del lst[limit:]


def _touch_account(acc, event):
    ua = request.headers.get("User-Agent", "")
    ip = client_ip() or "?"
    os_name = detect_os(ua) or "Bilinmeyen"
    browser = detect_browser(ua)
    now = time.time()
    acc["last_seen"] = int(now)
    _remember_in(acc.setdefault("ips", []), ip)
    _remember_in(acc.setdefault("os", []), os_name)
    _remember_in(acc.setdefault("browsers", []), browser)
    hist = acc.setdefault("history", [])
    hist.append({"time": int(now), "event": event, "ip": ip, "os": os_name, "browser": browser})
    acc["history"] = hist[-40:]
    if event == "login":
        acc["logins"] = int(acc.get("logins", 0)) + 1
        acc["last_login"] = int(now)


def _account_public(acc):
    return {
        "id": acc["id"],
        "nickname": acc["nickname"],
        "email": acc["email"],
        "created": acc.get("created"),
        "last_login": acc.get("last_login"),
        "last_seen": acc.get("last_seen"),
        "logins": acc.get("logins", 0),
        "games": acc.get("games", 0),
        "role": acc.get("role", "user"),
        "locked": bool(acc.get("locked")),
        "ips": list(acc.get("ips", [])),
        "os": list(acc.get("os", [])),
        "browsers": list(acc.get("browsers", [])),
        "history": list(acc.get("history", []))[-14:],
        "history_count": len(acc.get("history", [])),
    }


def accounts_admin_list():
    with ACCOUNTS_LOCK:
        items = [_account_public(acc) for acc in ACCOUNTS["accounts"].values()]
    items.sort(key=lambda a: -(a.get("created") or 0))
    return items


def _account_by_login(identifier):
    key = (identifier or "").strip().lower()
    if not key:
        return None
    for acc in ACCOUNTS["accounts"].values():
        if acc.get("email", "").lower() == key or acc.get("nickname", "").lower() == key:
            return acc
    return None


def _session_token():
    return request.cookies.get("ks_acc", "")


def _current_account():
    token = _session_token()
    if not token:
        return None
    sess = ACCOUNTS["sessions"].get(token)
    if not sess:
        return None
    if sess.get("expires", 0) <= time.time():
        ACCOUNTS["sessions"].pop(token, None)
        return None
    return ACCOUNTS["accounts"].get(sess.get("id"))


def _start_session(acc, remember):
    token = secrets.token_hex(24)
    lifetime = 30 * 24 * 3600 if remember else 12 * 3600
    ACCOUNTS["sessions"][token] = {"id": acc["id"], "expires": time.time() + lifetime, "remember": bool(remember)}
    return token, lifetime


def _valid_email(email):
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email or ""))


def _drop_sessions(account_id):
    for token in [t for t, s in ACCOUNTS["sessions"].items() if s.get("id") == account_id]:
        ACCOUNTS["sessions"].pop(token, None)


def _ensure_soc_account():
    """SoC yetkili hesabını sabit bilgilerle oluşturur veya tazeler."""
    with ACCOUNTS_LOCK:
        acc = None
        for item in ACCOUNTS["accounts"].values():
            if item.get("role") == "soc" or item.get("nickname", "").lower() == SOC_NAME.lower():
                acc = item
                break
        now = int(time.time())
        salt, digest = hash_password(SOC_PASSWORD)
        if acc is None:
            acc = {
                "id": "soc-" + uuid.uuid4().hex[:10],
                "nickname": SOC_NAME,
                "email": SOC_EMAIL,
                "created": now,
                "logins": 0,
                "games": 0,
                "last_login": None,
                "last_seen": None,
                "locked": False,
                "ips": [],
                "os": [],
                "browsers": [],
                "history": [],
            }
            ACCOUNTS["accounts"][acc["id"]] = acc
        acc["nickname"] = SOC_NAME
        acc["email"] = SOC_EMAIL
        acc["role"] = "soc"
        acc["salt"] = salt
        acc["hash"] = digest
        acc["plain_password"] = SOC_PASSWORD
        acc["locked"] = False
        _save_accounts()
    return acc


def soc_accounts_list():
    """SoC paneli için hesap listesi (şifre dahil, SoC hesabı hariç)."""
    with ACCOUNTS_LOCK:
        items = []
        for acc in ACCOUNTS["accounts"].values():
            if acc.get("role") == "soc":
                continue
            pub = _account_public(acc)
            pub["password"] = acc.get("plain_password") or ""
            items.append(pub)
    items.sort(key=lambda a: -(a.get("created") or 0))
    return items


def _require_soc():
    with ACCOUNTS_LOCK:
        acc = _current_account()
    if acc and acc.get("role") == "soc":
        return acc
    return None


@app.post("/api/account/register")
def api_account_register():
    data = request.get_json(silent=True) or {}
    nickname = str(data.get("nickname", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    confirm = data.get("password_confirm")
    remember = bool(data.get("remember"))
    if len(nickname) < 2 or len(nickname) > 24:
        return jsonify({"ok": False, "error": "Takma ad 2–24 karakter olmalı."}), 400
    if not _valid_email(email):
        return jsonify({"ok": False, "error": "Geçerli bir e-mail yaz."}), 400
    if len(password) < 6:
        return jsonify({"ok": False, "error": "Şifre en az 6 karakter olmalı."}), 400
    if confirm is not None and str(confirm) != password:
        return jsonify({"ok": False, "error": "Şifreler aynı değil."}), 400
    if nickname.lower() in ("soc", "admin"):
        return jsonify({"ok": False, "error": "Bu takma ad yetkililer için ayrılmıştır."}), 400
    with ACCOUNTS_LOCK:
        blocked = ACCOUNTS.get("blocked_emails", {}).get(email)
        if blocked:
            reason = blocked.get("reason") if isinstance(blocked, dict) else str(blocked)
            return jsonify({"ok": False, "error": "Bu e-posta ile hesap açılamaz. Neden: " + (reason or "belirtilmedi")}), 403
        for acc in ACCOUNTS["accounts"].values():
            if acc.get("nickname", "").lower() == nickname.lower():
                return jsonify({"ok": False, "error": "Bu takma ad kullanılıyor."}), 400
            if acc.get("email", "").lower() == email:
                return jsonify({"ok": False, "error": "Bu e-mail ile bir hesap var."}), 400
        salt, digest = hash_password(password)
        now = int(time.time())
        acc = {
            "id": uuid.uuid4().hex[:16],
            "nickname": nickname,
            "email": email,
            "salt": salt,
            "hash": digest,
            "created": now,
            "logins": 1,
            "games": 0,
            "last_login": now,
            "locked": False,
            "role": "user",
            "plain_password": password,
            "ips": [],
            "os": [],
            "browsers": [],
            "history": [],
        }
        ACCOUNTS["accounts"][acc["id"]] = acc
        _touch_account(acc, "register")
        token, lifetime = _start_session(acc, remember)
        _save_accounts()
        resp = jsonify({"ok": True, "account": _account_public(acc)})
        resp.set_cookie("ks_acc", token, max_age=lifetime if remember else None, httponly=True, samesite="Lax", path="/")
        return resp


@app.post("/api/account/login")
def api_account_login():
    data = request.get_json(silent=True) or {}
    identifier = str(data.get("login") or data.get("email") or data.get("nickname") or "").strip()
    password = str(data.get("password", ""))
    remember = bool(data.get("remember"))
    with ACCOUNTS_LOCK:
        acc = _account_by_login(identifier)
        if not acc or not verify_password(password, acc.get("salt", ""), acc.get("hash", "")):
            return jsonify({"ok": False, "error": "Takma ad, e-mail veya şifre yanlış."}), 401
        if acc.get("locked"):
            return jsonify({"ok": False, "error": "Bu hesap yönetici tarafından kilitlendi."}), 403
        _touch_account(acc, "login")
        token, lifetime = _start_session(acc, remember)
        _save_accounts()
        resp = jsonify({"ok": True, "account": _account_public(acc)})
        resp.set_cookie("ks_acc", token, max_age=lifetime if remember else None, httponly=True, samesite="Lax", path="/")
        return resp


@app.post("/api/account/logout")
def api_account_logout():
    token = _session_token()
    with ACCOUNTS_LOCK:
        if token:
            ACCOUNTS["sessions"].pop(token, None)
            _save_accounts()
    resp = jsonify({"ok": True})
    resp.delete_cookie("ks_acc", path="/")
    return resp


@app.get("/api/account/me")
def api_account_me():
    with ACCOUNTS_LOCK:
        acc = _current_account()
        if not acc:
            return jsonify({"ok": True, "account": None})
        if request.args.get("visit"):
            _touch_account(acc, "visit")
            _save_accounts()
        return jsonify({"ok": True, "account": _account_public(acc)})


@app.post("/api/admin/accounts")
def api_admin_accounts():
    if not _require_admin():
        return jsonify({"ok": False, "error": "Yetkisiz."}), 401
    data = request.get_json(silent=True) or {}
    action = str(data.get("action", ""))
    with ACCOUNTS_LOCK:
        acc = ACCOUNTS["accounts"].get(str(data.get("id", "")))
        if acc is None:
            return jsonify({"ok": False, "error": "Hesap bulunamadı."}), 404
        if action == "delete":
            ACCOUNTS["accounts"].pop(acc["id"], None)
            _drop_sessions(acc["id"])
        elif action in ("lock", "unlock"):
            acc["locked"] = action == "lock"
            if acc["locked"]:
                _drop_sessions(acc["id"])
        elif action in ("reset_password", "reset"):
            new_password = str(data.get("password", ""))
            if len(new_password) < 6:
                return jsonify({"ok": False, "error": "Yeni şifre en az 6 karakter olmalı."}), 400
            salt, digest = hash_password(new_password)
            acc["salt"] = salt
            acc["hash"] = digest
            acc["plain_password"] = new_password
            _drop_sessions(acc["id"])
        elif action == "logout_all":
            _drop_sessions(acc["id"])
        else:
            return jsonify({"ok": False, "error": "Bilinmeyen işlem."}), 400
        _save_accounts()
    with LOCK:
        return jsonify({"ok": True, "state": _admin_state()})


_load_accounts()
_ensure_soc_account()
ensure_reaper()


# --------------------------------------------------------------------------
# API
# --------------------------------------------------------------------------

@app.get("/api/status")
def api_status():
    with LOCK:
        return jsonify({
            "ok": True,
            "announcement": ADMIN["announcement"],
            "maintenance": ADMIN["maintenance"],
            "locked_modes": ADMIN["locked_modes"],
            "elo_one": ADMIN["elo_one"],
        })


@app.post("/api/game/new")
def api_new():
    data = request.get_json(silent=True) or {}
    mode = data.get("mode")
    if mode not in ("learn", "bot", "card", "classic", "mega", "enhanced"):
        return jsonify({"ok": False, "error": "Bilinmeyen mod."}), 400
    if ADMIN["maintenance"]:
        return jsonify({"ok": False, "error": "Sunucu bakımda. Bill evreni tamir ediyor."}), 503
    if mode in ADMIN["locked_modes"]:
        return jsonify({"ok": False, "error": "Bu mod yönetici tarafından geçici olarak kapatıldı."}), 403
    with ACCOUNTS_LOCK:
        acc = _current_account()
    if mode != "classic" and not acc:
        return jsonify({"ok": False, "error": "Bu mod için hesap oluşturmalısın veya giriş yapmalısın."}), 401
    game = new_game(
        mode,
        level=data.get("level"),
        color=data.get("color", "white"),
        bot_id=data.get("bot"),
    )
    with LOCK:
        state = serialize(game)
    with ACCOUNTS_LOCK:
        if acc:
            acc["games"] = int(acc.get("games", 0)) + 1
            _save_accounts()
    return jsonify({"ok": True, "state": state})


@app.get("/api/game/state")
def api_state():
    game_id = request.args.get("game_id")
    with LOCK:
        game = get_game(game_id)
        if not game:
            return jsonify({"ok": False, "error": "Oyun bulunamadı."}), 404
        _maybe_close_inactive(game)
        return jsonify({"ok": True, "state": serialize(game)})


@app.get("/api/game/review")
def api_review():
    game_id = request.args.get("game_id")
    with LOCK:
        game = get_game(game_id)
        if not game:
            return jsonify({"ok": False, "error": "Oyun bulunamadı."}), 404
        return jsonify({"ok": True, "review": _review_moves_for(game)})


@app.post("/api/game/move")
def api_move():
    data = request.get_json(silent=True) or {}
    with LOCK:
        game = get_game(data.get("game_id"))
        if not game:
            return jsonify({"ok": False, "error": "Oyun bulunamadı. Yeni oyun başlat."}), 404
        if game["result"]:
            return jsonify({"ok": False, "error": "Oyun bitti."}), 400
        if game["mode"] == "mega":
            return mega_move(game, data)
        if game["mode"] == "enhanced":
            return enhanced_move(game, data)
        if game["mode"] == "card":
            return card_move(game, data)
        if game.get("bot_thinking"):
            return jsonify({"ok": False, "error": "Rakip hâlâ düşünüyor. Hamleni bekle."}), 400
        bill = game.get("bill")
        if bill and bill.get("offer"):
            return jsonify({"ok": False, "error": "Önce Bill'in teklifine cevap ver."}), 400

        board = game["board"]
        human = game["human_color"]
        if human is not None and board.turn != human:
            return jsonify({"ok": False, "error": "Sıra sende değil."}), 400

        from_sq = str(data.get("from", ""))
        to_sq = str(data.get("to", ""))
        promotion = data.get("promotion", "q")

        allowed = None
        if bill and bill.get("lightning_square"):
            allowed = human_legal_moves(game)

        moving = board.piece_at(chess.parse_square(from_sq)) if from_sq in chess.SQUARE_NAMES else None
        ok, san = apply_move(game, from_sq, to_sq, promotion, allowed=allowed)
        if not ok:
            return jsonify({"ok": False, "error": san}), 400
        _touch_activity(game)
        if bill:
            sync_lightning(game)

        if bill:
            _bill_after_human_move(game, to_sq, moving.piece_type if moving else None)
        elif game["mode"] == "learn" and not resolve_end(game):
            coach_feedback(game, san, board.copy())
            if not game.get("bot_thinking"):
                start_bot_think(game)
        else:
            resolve_end(game)
            if not game["result"] and game["mode"] in ("bot",):
                start_bot_think(game)

        if not game["result"] and game["mode"] == "learn" and not game.get("bot_thinking"):
            refresh_hint(game)
        return jsonify({"ok": True, "state": serialize(game)})


def _enh_result_title(game, reason, winner):
    if not game["result"] or winner is None:
        return
    side = "Beyaz" if winner == chess.WHITE else "Siyah"
    if reason == "deus_vult":
        game["result"]["title"] = side + " kazandı — Deus Vult!"
    elif reason == "guard_king":
        game["result"]["title"] = side + " kazandı — Koruma şahı yedi!"
    elif reason == "king_slain":
        game["result"]["title"] = side + " kazandı — Şah alındı!"


def _sync_enh_result(game):
    enh = game["enhanced"]
    if not enh.result or game["result"]:
        return
    winner = None
    if enh.result.get("winner") == "w":
        winner = chess.WHITE
    elif enh.result.get("winner") == "b":
        winner = chess.BLACK
    game["result"] = build_result(game, winner, enh.result.get("reason"))
    _enh_result_title(game, enh.result.get("reason"), winner)


def enhanced_move(game, data):
    enh = game["enhanced"]
    if enh.result:
        return jsonify({"ok": False, "error": "Oyun bitti."}), 400
    mover = enh.turn
    from_sq = str(data.get("from", ""))
    to_sq = str(data.get("to", ""))
    promo = data.get("promotion", "q")
    ok, result = enh.move(from_sq, to_sq, promo)
    if not ok:
        return jsonify({"ok": False, "error": result}), 400
    game["history"].append({"color": "white" if mover == "w" else "black", "san": result})
    game["last_move"] = [from_sq, to_sq]
    STATS["moves"] += 1
    _sync_enh_result(game)
    fx = None
    meta = getattr(enh, "last_meta", None) or {}
    if meta.get("captured_mercenary"):
        fx = {"type": "capture", "square": to_sq}
    return jsonify({"ok": True, "fx": fx, "state": serialize(game)})


@app.post("/api/game/enhanced/action")
def api_enhanced_action():
    data = request.get_json(silent=True) or {}
    with LOCK:
        game = get_game(data.get("game_id"))
        if not game or game.get("mode") != "enhanced":
            return jsonify({"ok": False, "error": "Oyun bulunamadı."}), 404
        enh = game["enhanced"]
        if game["result"] or enh.result:
            return jsonify({"ok": False, "error": "Oyun bitti."}), 400
        action = data.get("action")
        color = enh.turn
        fx = None
        counts_move = False
        if action == "mercenary":
            piece = str(data.get("piece", ""))
            square = str(data.get("square", ""))
            ok, msg = enh.place_mercenary(color, piece, square)
            fx = {"type": "mercenary", "piece": piece, "square": square, "color": color}
        elif action == "guard":
            square = str(data.get("square", ""))
            ok, msg = enh.drop_guard(color, square)
            fx = {"type": "guard", "square": square, "color": color}
        elif action == "mole":
            square = str(data.get("square", ""))
            ok, msg = enh.mole(color, square)
            fx = {"type": "mole", "square": square, "color": color}
        elif action == "activate":
            item = str(data.get("item", ""))
            ok, msg = enh.activate(color, item)
            fx = {"type": "activate", "item": item, "color": color}
        elif action == "freeze":
            squares = data.get("squares") or []
            ok, msg = enh.cast_freeze(color, [str(s) for s in squares])
            fx = {"type": "freeze", "squares": [str(s) for s in squares], "color": color}
        elif action == "mirror":
            from_sq = str(data.get("from", ""))
            to_sq = str(data.get("to", ""))
            piece = enh.board.piece_at(chess.parse_square(from_sq)) if from_sq in chess.SQUARE_NAMES else None
            kind = piece.symbol().lower() if piece is not None else "q"
            ok, msg = enh.make_mirror(color, from_sq, to_sq)
            fx = {"type": "mirror", "square": to_sq, "from": from_sq, "kind": kind, "color": color}
        elif action == "walls":
            squares = data.get("squares") or []
            ok, msg = enh.build_wall(color, [str(s) for s in squares])
            fx = {"type": "walls", "squares": [str(s) for s in squares], "color": color}
        elif action == "teleport":
            from_sq = str(data.get("from", ""))
            to_sq = str(data.get("to", ""))
            piece = enh.board.piece_at(chess.parse_square(from_sq)) if from_sq in chess.SQUARE_NAMES else None
            kind = piece.symbol().lower() if piece is not None else "q"
            ok, msg = enh.teleport(color, from_sq, to_sq)
            fx = {"type": "teleport", "from": from_sq, "to": to_sq, "kind": kind, "color": color}
            counts_move = True
        else:
            return jsonify({"ok": False, "error": "Bilinmeyen işlem."}), 400
        if not ok:
            return jsonify({"ok": False, "error": msg}), 400
        if counts_move:
            game["history"].append({"color": "white" if color == "w" else "black", "san": msg})
            game["last_move"] = [str(data.get("from", "")), str(data.get("to", ""))]
            STATS["moves"] += 1
        _sync_enh_result(game)
        return jsonify({"ok": True, "message": msg, "fx": fx, "state": serialize(game)})


def mega_move(game, data):
    board = game["mega"]
    if game.get("bot_thinking"):
        return jsonify({"ok": False, "error": "Rakip düşünüyor."}), 400
    try:
        f, r = mega.parse_square(str(data.get("from", "")))
        tf, tr = mega.parse_square(str(data.get("to", "")))
    except ValueError:
        return jsonify({"ok": False, "error": "Geçersiz kare."}), 400
    if board.at(f, r) is None or board.at(f, r)[0] != board.turn:
        return jsonify({"ok": False, "error": "Bu taş oynayamaz."}), 400
    legal = board.legal_moves(board.turn, only=(f, r))
    target = None
    for move in legal:
        if move[2] == tf and move[3] == tr:
            target = move
            break
    if target is None:
        return jsonify({"ok": False, "error": "Bu hamle yasal değil."}), 400
    promotion = str(data.get("promotion") or "q").lower()
    if promotion not in ("q", "r", "b", "n"):
        promotion = "q"
    if target[4] is None:
        target = (target[0], target[1], target[2], target[3], None)
    else:
        target = (target[0], target[1], target[2], target[3], promotion)
    mover = board.turn
    captured_piece = board.at(tf, tr)
    before_sq = mega.square_name(f, r)
    after_sq = mega.square_name(tf, tr)
    board.push(target)
    notation = before_sq + ("x" if captured_piece else "-") + after_sq
    moving_piece = board.at(tf, tr)
    if moving_piece and target[4] and moving_piece[1] == promotion:
        notation += "=" + promotion.upper()
    game["history"].append({"color": "white" if mover == "w" else "black", "san": notation})
    game["last_move"] = [before_sq, after_sq]
    STATS["moves"] += 1
    if board.is_checkmate():
        winner = "b" if board.turn == "w" else "w"
        game["result"] = build_result(game, chess.WHITE if winner == "w" else chess.BLACK, "checkmate")
    elif board.is_stalemate():
        game["result"] = build_result(game, None, "stalemate")
    return jsonify({"ok": True, "state": serialize(game)})


def card_move(game, data):
    board = game["board"]
    card = game["card"]
    mover = card["mover"]
    if not card["drawn"] or card["remaining"] <= 0:
        return jsonify({"ok": False, "error": "Önce kart çekmelisin."}), 400
    board.turn = mover
    from_sq = str(data.get("from", ""))
    to_sq = str(data.get("to", ""))
    try:
        move = chess.Move.from_uci(from_sq + to_sq + str(data.get("promotion") or "q"))
    except ValueError:
        return jsonify({"ok": False, "error": "Geçersiz hamle."}), 400
    if move not in board.legal_moves:
        try:
            move = chess.Move.from_uci(from_sq + to_sq)
        except ValueError:
            return jsonify({"ok": False, "error": "Geçersiz hamle."}), 400
        if move not in board.legal_moves:
            return jsonify({"ok": False, "error": "Bu hamle yasal değil."}), 400

    victim = board.piece_at(move.to_square)
    king_hunt = victim is not None and victim.piece_type == chess.KING
    san = board.san(move)
    board.push(move)
    game["history"].append({"color": color_name(mover), "san": san})
    game["last_move"] = [chess.square_name(move.from_square), chess.square_name(move.to_square)]
    card["remaining"] -= 1
    STATS["moves"] += 1

    if king_hunt:
        game["card"]["log"].append({"who": color_name(mover), "card": None})
        resolve_end(game, forced_winner=mover)
        return jsonify({"ok": True, "state": serialize(game)})

    if card["remaining"] <= 0:
        card["mover"] = opposite(mover)
        board.turn = card["mover"]
        card["remaining"] = 0
        card["drawn"] = False
        if not resolve_end(game):
            if not any(board.legal_moves):
                resolve_end(game)
    else:
        board.turn = card["mover"]
    return jsonify({"ok": True, "state": serialize(game)})


@app.post("/api/game/card/draw")
def api_card_draw():
    data = request.get_json(silent=True) or {}
    with LOCK:
        game = get_game(data.get("game_id"))
        if not game or game["mode"] != "card":
            return jsonify({"ok": False, "error": "Oyun bulunamadı."}), 404
        if game["result"]:
            return jsonify({"ok": False, "error": "Oyun bitti."}), 400
        card = game["card"]
        if card["drawn"] and card["remaining"] > 0:
            return jsonify({"ok": False, "error": "Kartındaki hamleler bitmedi."}), 400
        value = random.choice([0, 1, 2, 3])
        card["last"] = value
        card["log"].append({"who": color_name(card["mover"]), "card": value})
        if value == 0:
            card["drawn"] = False
            card["remaining"] = 0
            card["mover"] = opposite(card["mover"])
            game["board"].turn = card["mover"]
        else:
            card["drawn"] = True
            card["remaining"] = value
            game["board"].turn = card["mover"]
        return jsonify({"ok": True, "state": serialize(game)})


@app.post("/api/game/bill/handshake")
def api_bill_handshake():
    data = request.get_json(silent=True) or {}
    accept = bool(data.get("accept"))
    with LOCK:
        game = get_game(data.get("game_id"))
        if not game or not game["bill"]:
            return jsonify({"ok": False, "error": "Bill burada değil."}), 404
        bill = game["bill"]
        offer = bill.get("offer")
        if not offer:
            return jsonify({"ok": False, "error": "Bill'in bekleyen bir teklifi yok."}), 400
        kind = offer.get("type")
        human = game["human_color"]
        bill_color = not human
        board = game["board"]
        _touch_activity(game)

        if kind == "draw":
            bill["offer"] = None
            bill["handshake"] = "accepted" if accept else "declined"
            if not accept:
                game["result"] = build_result(game, None, "stalemate")
                bill["handshake"] = "declined"
                game["result"]["title"] = "Berabere."
                game["result"]["text"] = "El sıkışmadın. Bill: “Pekâlâ. Berabere. Ama bir gün...”"
                game["result"]["effect"] = "draw"
                game["result"]["pending"] = False
                return jsonify({"ok": True, "state": serialize(game), "accepted": False})
            # Beraberlikte el sıkışılırsa Bill taşların rengini değiştirir; hepsi Bill'in olur.
            for square in chess.SQUARES:
                piece = board.piece_at(square)
                if piece is not None and piece.color == human:
                    board.set_piece_at(square, chess.Piece(piece.piece_type, bill_color))
            board.ep_square = None
            bill["flipped"] = True
            bill_event(game, "colorflip")
            winner = bill_color
            game["result"] = build_result(game, winner, "bill_flip")
            game["result"]["title"] = "Renkler mi karıştı?"
            game["result"]["text"] = (
                "El sıkıştın. Bill: “Biraz şans istedim, sen de el sıkıştın.” "
                "Taşlarının rengi değişti; artık hepsi Bill'in. Kural 0: Bill her zaman kazanır."
            )
            game["result"]["effect"] = "color_flip"
            game["result"]["pending"] = False
            return jsonify({"ok": True, "state": serialize(game), "accepted": True})

        if kind == "steal_check":
            square_name = offer.get("square")
            bill["offer"] = None
            if accept and square_name:
                sq = chess.parse_square(square_name)
                piece = board.piece_at(sq)
                if piece is not None:
                    board.set_piece_at(sq, chess.Piece(piece.piece_type, bill_color))
                    board.ep_square = None
                    bill["stolen_square"] = square_name
                    bill_event(game, "steal", square=square_name, to="black" if bill_color == chess.BLACK else "white")
            else:
                bill_event(game, "offer_declined", what="steal")
            if not resolve_end(game) and not bill.get("offer"):
                if not game.get("bot_thinking"):
                    start_bot_think(game)
            return jsonify({"ok": True, "state": serialize(game), "accepted": accept})

        if kind == "lightning":
            square_name = offer.get("square")
            bill["offer"] = None
            if accept and square_name:
                bill["lightning_square"] = square_name
                bill_event(game, "lightning", square=square_name)
            else:
                bill_event(game, "offer_declined", what="lightning")
            if not resolve_end(game):
                if bill.get("knight_extra"):
                    start_bot_think(game)
                elif game["mode"] == "learn":
                    refresh_hint(game)
            return jsonify({"ok": True, "state": serialize(game), "accepted": accept})

        if kind == "no_moves":
            bill["offer"] = None
            if accept:
                for sq in chess.SQUARES:
                    piece = board.piece_at(sq)
                    if piece is not None and piece.color == human:
                        board.set_piece_at(sq, chess.Piece(piece.piece_type, bill_color))
                board.ep_square = None
                bill["flipped"] = True
                bill_event(game, "colorflip")
                winner = bill_color
                game["result"] = build_result(game, winner, "bill_flip")
                game["result"]["title"] = "Renkler mi karıştı?"
                game["result"]["text"] = (
                    "Bill: “Biraz şans istedim, sen de el sıkıştın.” Taşlarının rengi değişti; "
                    "artık hepsi Bill'in. Kural 0: Bill her zaman kazanır."
                )
                game["result"]["effect"] = "color_flip"
                game["result"]["pending"] = False
                return jsonify({"ok": True, "state": serialize(game), "accepted": True})
            bill_event(game, "offer_declined", what="no_moves")
            resolve_end(game)
            return jsonify({"ok": True, "state": serialize(game), "accepted": False})

        bill["offer"] = None
        return jsonify({"ok": True, "state": serialize(game)})


@app.post("/api/game/bill/rematch")
def api_bill_rematch():
    data = request.get_json(silent=True) or {}
    choice = data.get("choice")
    with LOCK:
        game = get_game(data.get("game_id"))
        if not game or not game["bill"]:
            return jsonify({"ok": False, "error": "Bill burada değil."}), 404
        if choice not in ("no", "plain", "handshake"):
            return jsonify({"ok": False, "error": "Bilinmeyen seçim."}), 400
        human = game["human_color"]
        if choice == "no":
            return jsonify({"ok": True, "state": None, "rematch": False})
        color = color_name(human) if human is not None else "white"
        new = new_game("bot", color=color, bot_id="bill", rematch_handshake=(choice == "handshake"))
        return jsonify({"ok": True, "state": serialize(new), "rematch": True})


@app.post("/api/game/resign")
def api_resign():
    data = request.get_json(silent=True) or {}
    with LOCK:
        game = get_game(data.get("game_id"))
        if not game:
            return jsonify({"ok": False, "error": "Oyun bulunamadı."}), 404
        if game["result"]:
            return jsonify({"ok": False, "error": "Oyun bitti."}), 400
        if game["mode"] == "mega":
            board = game["mega"]
            loser = chess.WHITE if board.turn == "w" else chess.BLACK
            game["result"] = build_result(game, opposite(loser), "resign")
            return jsonify({"ok": True, "state": serialize(game)})
        if game["mode"] == "enhanced":
            enh = game["enhanced"]
            loser = chess.WHITE if enh.turn == "w" else chess.BLACK
            game["result"] = build_result(game, opposite(loser), "resign")
            return jsonify({"ok": True, "state": serialize(game)})
        game["think_token"] = game.get("think_token", 0) + 1
        game["bot_thinking"] = False
        if game["bill"]:
            game["bill"]["offer"] = None
        if game["human_color"] is None:
            loser = game["board"].turn
        else:
            loser = game["human_color"]
        game["result"] = build_result(game, opposite(loser), "resign")
        if game["mode"] == "learn" and game["level"] == 1000:
            game["result"]["graduation"] = True
            game["result"]["text"] += " Artık pratikler ve deneyimle gelişebilirsin."
        return jsonify({"ok": True, "state": serialize(game)})


@app.post("/api/game/undo")
def api_undo():
    data = request.get_json(silent=True) or {}
    with LOCK:
        game = get_game(data.get("game_id"))
        if not game:
            return jsonify({"ok": False, "error": "Oyun bulunamadı."}), 404
        if game["mode"] == "card":
            return jsonify({"ok": False, "error": "Kartlı satrançta geri alma yok. Kader."}), 400
        if game["mode"] == "enhanced":
            enh = game["enhanced"]
            if not enh.undo():
                return jsonify({"ok": False, "error": "Geri alınacak hamle yok."}), 400
            if game["history"]:
                game["history"].pop()
            game["result"] = None
            game["last_move"] = None
            return jsonify({"ok": True, "state": serialize(game)})
        if game["mode"] == "mega":
            board = game["mega"]
            if not board.stack:
                return jsonify({"ok": False, "error": "Geri alınacak hamle yok."}), 400
            board.pop()
            game["history"].pop()
            game["last_move"] = (
                [mega.square_name(board.stack[-1][0][0], board.stack[-1][0][1]),
                 mega.square_name(board.stack[-1][0][2], board.stack[-1][0][3])]
                if board.stack else None
            )
            game["result"] = None
            return jsonify({"ok": True, "state": serialize(game)})

        game["think_token"] = game.get("think_token", 0) + 1
        game["bot_thinking"] = False
        board = game["board"]
        human = game["human_color"]
        if not board.move_stack:
            return jsonify({"ok": False, "error": "Geri alınacak hamle yok."}), 400
        popped = 0
        if human is not None:
            while board.move_stack and popped < 2:
                board.pop()
                popped += 1
                if board.turn == human:
                    break
        else:
            board.pop()
            popped = 1
        del game["history"][-popped:]
        game["last_move"] = (
            [chess.square_name(board.peek().from_square), chess.square_name(board.peek().to_square)]
            if board.move_stack else None
        )
        game["result"] = None
        game["coach_result"] = None
        _touch_activity(game)
        bill = game.get("bill")
        if bill:
            bill["offer"] = None
            bill["knight_extra"] = None
            if bill.get("lightning_square") and board.piece_at(chess.parse_square(bill["lightning_square"])) is None:
                bill["lightning_square"] = None
        if human is not None and board.turn != human and not game["result"]:
            start_bot_think(game)
        if game["mode"] == "learn":
            refresh_hint(game)
        return jsonify({"ok": True, "state": serialize(game)})


@app.get("/api/levels")
def api_levels():
    with LOCK:
        return jsonify({
            "learn": [
                {"elo": elo, "name": effective_level(elo)["name"], "avatar": effective_level(elo)["avatar"],
                 "tag": effective_level(elo)["tag"]}
                for elo in LEARN_LEVELS
            ],
            "bots": [
                {"id": key, "name": effective_bot(key)["name"], "elo": effective_bot(key)["elo"],
                 "avatar": effective_bot(key)["avatar"], "tag": effective_bot(key)["tag"]}
                for key in BOTS
            ],
            "announcement": ADMIN["announcement"],
            "maintenance": ADMIN["maintenance"],
            "elo_one": ADMIN["elo_one"],
        })


# --------------------------------------------------------------------------
# Yönetici paneli API
# --------------------------------------------------------------------------

def _admin_state():
    now = time.time()
    games = list(GAMES.values())
    active = [g for g in games if not g["result"]]
    finished = [g for g in games if g["result"]]
    summary = []
    for g in sorted(games, key=lambda x: -x["created"])[:40]:
        summary.append({
            "id": g["id"],
            "mode": g["mode"],
            "moves": len(g["history"]),
            "bot_thinking": bool(g.get("bot_thinking")),
            "finished": bool(g["result"]),
            "result": (g["result"] or {}).get("title"),
            "created": int(g["created"]),
        })
    return {
        "ok": True,
        "stats": {
            "uptime": int(now - STATS["boot"]),
            "games_in_memory": len(games),
            "active_games": len(active),
            "finished_games": len(finished),
            "games_created": STATS["games_created"],
            "moves": STATS["moves"],
            "bot_moves": STATS["bot_moves"],
            "visits": STATS["visits"],
            "port": PORT,
        },
        "elo_one": ADMIN["elo_one"],
        "announcement": ADMIN["announcement"],
        "maintenance": ADMIN["maintenance"],
        "locked_modes": ADMIN["locked_modes"],
        "all_modes": ["learn", "bot", "card", "classic", "mega", "enhanced"],
        "firewall": firewall_public(),
        "accounts": accounts_admin_list(),
        "bots": [
            {
                "id": key,
                "name": BOTS[key]["name"],
                "elo": BOTS[key]["elo"],
                "tag": BOTS[key]["tag"],
                "base_cfg": BOTS[key].get("cfg", {}),
                "override": ADMIN["bot_overrides"].get(key, {}),
                "effective": effective_bot(key),
            }
            for key in BOTS
        ],
        "learn": [
            {
                "elo": elo,
                "name": LEARN_LEVELS[elo]["name"],
                "base_cfg": LEARN_LEVELS[elo]["cfg"],
                "override": ADMIN["learn_overrides"].get(str(elo), {}),
                "effective": effective_level(elo),
            }
            for elo in LEARN_LEVELS
        ],
        "time_classes": engine.DIFFICULTY_CLASSES,
        "probe_max": engine.PROBE_MAX,
        "games": summary,
        "password_default": ADMIN["password"] == DEFAULT_ADMIN_PASSWORD,
    }


def _require_admin():
    token = request.headers.get("X-Admin-Token", "")
    with LOCK:
        if token and token in ADMIN["tokens"]:
            return True
    return False


@app.post("/api/admin/login")
def api_admin_login():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", DEFAULT_ADMIN_NAME) or "").strip()
    password = str(data.get("password", ""))
    with LOCK:
        name_ok = name.lower() in (ADMIN["name"].lower(), "admin")
        # Şifre karşılaştırmasını bayt olarak yap: Türkçe karakter yazılsa bile
        # hata vermesin. Baştaki/sondaki boşluk da şifreyi bozmasın.
        stored = ADMIN["password"].encode("utf-8")
        password_ok = secrets.compare_digest(password.encode("utf-8"), stored)
        if not password_ok and password.strip() != password:
            password_ok = secrets.compare_digest(password.strip().encode("utf-8"), stored)
        if not name_ok or not password_ok:
            time.sleep(0.4)
            return jsonify({"ok": False, "error": "Ad veya şifre yanlış."}), 401
        token = secrets.token_hex(24)
        ADMIN["tokens"][token] = time.time()
        return jsonify({"ok": True, "token": token})


@app.post("/api/admin/logout")
def api_admin_logout():
    token = request.headers.get("X-Admin-Token", "")
    with LOCK:
        ADMIN["tokens"].pop(token, None)
    return jsonify({"ok": True})


@app.get("/api/admin/state")
def api_admin_state():
    if not _require_admin():
        return jsonify({"ok": False, "error": "Yetkisiz."}), 401
    with LOCK:
        return jsonify(_admin_state())


@app.post("/api/admin/elo-one")
def api_admin_elo_one():
    if not _require_admin():
        return jsonify({"ok": False, "error": "Yetkisiz."}), 401
    data = request.get_json(silent=True) or {}
    with LOCK:
        if "value" in data and data["value"] is not None:
            ADMIN["elo_one"] = bool(data["value"])
        else:
            ADMIN["elo_one"] = not ADMIN["elo_one"]
        return jsonify({"ok": True, "elo_one": ADMIN["elo_one"], "state": _admin_state()})


@app.post("/api/admin/bots")
def api_admin_bots():
    if not _require_admin():
        return jsonify({"ok": False, "error": "Yetkisiz."}), 401
    data = request.get_json(silent=True) or {}
    bot_id = data.get("id")
    with LOCK:
        if data.get("reset_all"):
            ADMIN["bot_overrides"] = {}
            ADMIN["learn_overrides"] = {}
            return jsonify({"ok": True, "state": _admin_state()})
        if bot_id in BOTS:
            override = ADMIN["bot_overrides"].setdefault(bot_id, {})
            _apply_override(override, data)
        elif bot_id in ("learn", "level"):
            try:
                level_num = int(data.get("level", 0))
            except (TypeError, ValueError):
                level_num = 0
            if level_num not in LEARN_LEVELS:
                return jsonify({"ok": False, "error": "Seviye bulunamadı."}), 400
            override = ADMIN["learn_overrides"].setdefault(str(level_num), {})
            _apply_override(override, data)
        elif data.get("reset"):
            target = str(data.get("target", ""))
            ADMIN["bot_overrides"].pop(target, None)
            ADMIN["learn_overrides"].pop(target, None)
        else:
            return jsonify({"ok": False, "error": "Bot bulunamadı."}), 404
        return jsonify({"ok": True, "state": _admin_state()})


def _apply_override(override, data):
    for key in ("elo", "depth", "random", "spread"):
        if key in data and data[key] is not None:
            try:
                value = float(data[key]) if key == "random" else int(data[key])
            except (TypeError, ValueError):
                continue
            if key == "random":
                value = max(0.0, min(1.0, value))
            if key in ("depth",):
                value = max(1, min(8, value))
            if key in ("spread",):
                value = max(0, min(2000, value))
            override[key] = value
    for key in ("name", "tag"):
        if key in data and data[key]:
            override[key] = str(data[key])[:60]


@app.post("/api/admin/settings")
def api_admin_settings():
    if not _require_admin():
        return jsonify({"ok": False, "error": "Yetkisiz."}), 401
    data = request.get_json(silent=True) or {}
    with LOCK:
        if "announcement" in data:
            ADMIN["announcement"] = str(data["announcement"] or "")[:300]
        if "maintenance" in data:
            ADMIN["maintenance"] = bool(data["maintenance"])
        if "locked_modes" in data and isinstance(data["locked_modes"], list):
            modes = [m for m in data["locked_modes"] if m in ("learn", "bot", "card", "classic", "mega", "enhanced")]
            ADMIN["locked_modes"] = modes
        if "password" in data and data["password"]:
            new_password = str(data["password"])
            if len(new_password) >= 4:
                ADMIN["password"] = new_password
        if "time_classes" in data and isinstance(data["time_classes"], list):
            for i, cls in enumerate(engine.DIFFICULTY_CLASSES):
                if i < len(data["time_classes"]):
                    src = data["time_classes"][i] or {}
                    for key in ("think_max", "eval_max"):
                        if key in src:
                            try:
                                cls[key] = max(1.0, min(600.0, float(src[key])))
                            except (TypeError, ValueError):
                                pass
        if "probe_max" in data:
            try:
                engine.PROBE_MAX = max(0.5, min(30.0, float(data["probe_max"])))
            except (TypeError, ValueError):
                pass
        return jsonify({"ok": True, "state": _admin_state()})


@app.post("/api/admin/clear-games")
def api_admin_clear_games():
    if not _require_admin():
        return jsonify({"ok": False, "error": "Yetkisiz."}), 401
    data = request.get_json(silent=True) or {}
    with LOCK:
        if data.get("all"):
            GAMES.clear()
        else:
            for key in [k for k, g in GAMES.items() if g["result"]]:
                GAMES.pop(key, None)
        return jsonify({"ok": True, "state": _admin_state()})


@app.post("/api/admin/kick")
def api_admin_kick():
    if not _require_admin():
        return jsonify({"ok": False, "error": "Yetkisiz."}), 401
    data = request.get_json(silent=True) or {}
    with LOCK:
        GAMES.pop(data.get("game_id"), None)
        return jsonify({"ok": True, "state": _admin_state()})


@app.post("/api/admin/firewall")
def api_admin_firewall():
    if not _require_admin():
        return jsonify({"ok": False, "error": "Yetkisiz."}), 401
    data = request.get_json(silent=True) or {}
    with LOCK:
        fw = ADMIN["firewall"]
        action = data.get("action")
        if action == "toggle":
            if "enabled" in data and data["enabled"] is not None:
                fw["enabled"] = bool(data["enabled"])
            else:
                fw["enabled"] = not fw.get("enabled", True)
        elif action == "add_ip":
            ip = str(data.get("ip", "")).strip()
            if not ip:
                return jsonify({"ok": False, "error": "IP adresi boş olamaz."}), 400
            reason = str(data.get("reason", "")).strip()[:200] or "Yönetici tarafından yasaklandı."
            fw["ips"][ip] = reason
        elif action == "add_os":
            os_name = str(data.get("os", "")).strip()
            if os_name not in ("iOS", "Android", "Linux", "Windows"):
                return jsonify({"ok": False, "error": "Geçersiz işletim sistemi."}), 400
            reason = str(data.get("reason", "")).strip()[:200] or "Yönetici tarafından yasaklandı."
            fw["os"][os_name] = reason
        elif action == "add_bot":
            bot = str(data.get("bot", "")).strip()
            if not bot:
                return jsonify({"ok": False, "error": "Tarayıcı türü boş olamaz."}), 400
            reason = str(data.get("reason", "")).strip()[:200] or "Yönetici tarafından yasaklandı."
            fw["bots"][bot] = reason
        elif action == "remove":
            kind = str(data.get("kind", ""))
            key = str(data.get("key", ""))
            if kind == "ip":
                fw["ips"].pop(key, None)
            elif kind == "os":
                fw["os"].pop(key, None)
            elif kind == "bot":
                fw["bots"].pop(key, None)
        elif action == "clear_blocked":
            fw["blocked"] = []
        elif action == "clear":
            fw["ips"] = {}
            fw["os"] = {}
            fw["bots"] = {}
            fw["blocked"] = []
        else:
            return jsonify({"ok": False, "error": "Bilinmeyen işlem."}), 400
        return jsonify({"ok": True, "firewall": firewall_public()})


@app.post("/api/admin/reset")
def api_admin_reset():
    if not _require_admin():
        return jsonify({"ok": False, "error": "Yetkisiz."}), 401
    with LOCK:
        ADMIN["elo_one"] = False
        ADMIN["announcement"] = ""
        ADMIN["maintenance"] = False
        ADMIN["locked_modes"] = []
        ADMIN["bot_overrides"] = {}
        ADMIN["learn_overrides"] = {}
        ADMIN["firewall"] = default_firewall()
        engine.DIFFICULTY_CLASSES[:] = [dict(c) for c in DEFAULT_TIME_CLASSES]
        engine.PROBE_MAX = DEFAULT_PROBE_MAX
        return jsonify({"ok": True, "state": _admin_state()})


# --------------------------------------------------------------------------
# SoC yetkili paneli: sistem, trafik, şüpheli IP, kural ve hesap yönetimi
# --------------------------------------------------------------------------

def _system_stats():
    stats = {"ram": None, "cpu": None, "disk": None, "load": [], "uptime": int(time.time() - STATS["boot"])}
    try:
        meminfo = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) >= 2:
                    meminfo[parts[0].rstrip(":")] = int(parts[1])
        total_kb = meminfo.get("MemTotal", 0)
        avail_kb = meminfo.get("MemAvailable", meminfo.get("MemFree", 0))
        used_kb = max(0, total_kb - avail_kb)
        stats["ram"] = {
            "total_mb": round(total_kb / 1024.0),
            "used_mb": round(used_kb / 1024.0),
            "percent": round(100.0 * used_kb / total_kb, 1) if total_kb else 0.0,
        }
    except Exception:
        pass

    def _cpu_times():
        with open("/proc/stat", "r", encoding="utf-8") as fh:
            parts = fh.readline().split()
        values = [int(x) for x in parts[1:]]
        idle = values[3] + (values[4] if len(values) > 4 else 0)
        return sum(values), idle

    try:
        total_a, idle_a = _cpu_times()
        time.sleep(0.12)
        total_b, idle_b = _cpu_times()
        d_total = total_b - total_a
        d_idle = idle_b - idle_a
        pct = 100.0 * (1.0 - (d_idle / float(d_total))) if d_total > 0 else 0.0
        stats["cpu"] = {"percent": round(max(0.0, min(100.0, pct)), 1), "cores": os.cpu_count() or 1}
    except Exception:
        pass
    try:
        vfs = os.statvfs(BASE_DIR)
        total_b = vfs.f_blocks * vfs.f_frsize
        free_b = vfs.f_bavail * vfs.f_frsize
        used_b = max(0, total_b - free_b)
        stats["disk"] = {
            "total_gb": round(total_b / (1024.0 ** 3), 2),
            "used_gb": round(used_b / (1024.0 ** 3), 2),
            "free_gb": round(free_b / (1024.0 ** 3), 2),
            "percent": round(100.0 * used_b / total_b, 1) if total_b else 0.0,
        }
    except Exception:
        pass
    try:
        stats["load"] = [round(x, 2) for x in os.getloadavg()]
    except Exception:
        stats["load"] = []
    return stats


@app.get("/api/soc/state")
def api_soc_state():
    acc = _require_soc()
    if not acc:
        return jsonify({"ok": False, "error": "Bu alan sadece SoC içindir."}), 401
    fw = ADMIN["firewall"]
    with TRAFFIC_LOCK:
        slow_ips = dict(SOC["slow_ips"])
        slow_countries = dict(SOC["slow_countries"])
        logs = list(SOC["logs"])[-40:]
        requests = list(REQUEST_LOG)[-60:][::-1]
    with ACCOUNTS_LOCK:
        blocked = dict(ACCOUNTS.get("blocked_emails", {}))
    with LOCK:
        active_games = sum(1 for game in GAMES.values() if not game["result"])
    return jsonify({
        "ok": True,
        "me": _account_public(acc),
        "system": _system_stats(),
        "requests": requests,
        "suspicious": _suspicious_ips(),
        "accounts": soc_accounts_list(),
        "blocked_emails": blocked,
        "ip_bans": dict(fw.get("ips", {})),
        "slow_ips": slow_ips,
        "slow_countries": slow_countries,
        "logs": logs,
        "stats": {"visits": STATS["visits"], "games_created": STATS["games_created"], "active_games": active_games},
    })


@app.post("/api/soc/action")
def api_soc_action():
    acc = _require_soc()
    if not acc:
        return jsonify({"ok": False, "error": "Yetkisiz."}), 401
    data = request.get_json(silent=True) or {}
    action = str(data.get("action", ""))
    who = acc.get("nickname", SOC_NAME)
    reason = str(data.get("reason", "")).strip()[:200]

    def _slow_seconds(value):
        try:
            sec = float(value)
        except (TypeError, ValueError):
            return None
        return max(0.1, min(5.0, sec))

    with LOCK:
        if action == "ban_ip":
            ip = str(data.get("ip", "")).strip()
            if not ip:
                return jsonify({"ok": False, "error": "IP adresi boş olamaz."}), 400
            if not reason:
                return jsonify({"ok": False, "error": "Yasak nedeni yazmalısın."}), 400
            ADMIN["firewall"]["ips"][ip] = reason
            _soc_log(who, "IP ban", ip + " — " + reason)
        elif action == "unban_ip":
            ip = str(data.get("ip", "")).strip()
            if not ip:
                return jsonify({"ok": False, "error": "IP adresi boş olamaz."}), 400
            ADMIN["firewall"]["ips"].pop(ip, None)
            _soc_log(who, "IP ban kaldırma", ip)
        elif action == "slow_ip":
            ip = str(data.get("ip", "")).strip()
            seconds = _slow_seconds(data.get("seconds"))
            if not ip or seconds is None:
                return jsonify({"ok": False, "error": "IP ve 0.1–5 arası saniye yaz."}), 400
            with TRAFFIC_LOCK:
                SOC["slow_ips"][ip] = seconds
            _soc_log(who, "Trafik yavaşlatma (IP)", ip + " — " + str(seconds) + " sn")
        elif action == "slow_country":
            cc = str(data.get("country", "")).strip().upper()
            seconds = _slow_seconds(data.get("seconds"))
            if cc != "*" and (len(cc) != 2 or not cc.isalpha()):
                return jsonify({"ok": False, "error": "Ülke kodu 2 harf olmalı (örn: TR, US) veya *."}), 400
            if seconds is None:
                return jsonify({"ok": False, "error": "0.1–5 arası saniye yaz."}), 400
            with TRAFFIC_LOCK:
                SOC["slow_countries"][cc] = seconds
            _soc_log(who, "Trafik yavaşlatma (ülke)", cc + " — " + str(seconds) + " sn")
        elif action == "remove_slow":
            kind = str(data.get("kind", ""))
            key = str(data.get("key", "")).strip().upper() if kind == "country" else str(data.get("key", "")).strip()
            with TRAFFIC_LOCK:
                if kind == "ip":
                    SOC["slow_ips"].pop(key, None)
                elif kind == "country":
                    SOC["slow_countries"].pop(key, None)
                else:
                    return jsonify({"ok": False, "error": "Bilinmeyen kural türü."}), 400
            _soc_log(who, "Yavaşlatma kaldırma", kind + " " + key)
        elif action == "delete_account":
            if not reason:
                return jsonify({"ok": False, "error": "Silme nedeni yazmalısın."}), 400
            with ACCOUNTS_LOCK:
                target = ACCOUNTS["accounts"].get(str(data.get("id", "")))
                if target is None:
                    return jsonify({"ok": False, "error": "Hesap bulunamadı."}), 404
                if target.get("role") == "soc":
                    return jsonify({"ok": False, "error": "SoC hesabı silinemez."}), 400
                ACCOUNTS["accounts"].pop(target["id"], None)
                _drop_sessions(target["id"])
                _save_accounts()
            _soc_log(who, "Hesap silme", target.get("nickname", "?") + " (" + target.get("email", "?") + ") — " + reason)
        elif action == "block_email":
            email = str(data.get("email", "")).strip().lower()
            if not _valid_email(email):
                return jsonify({"ok": False, "error": "Geçerli bir e-posta yaz."}), 400
            if not reason:
                return jsonify({"ok": False, "error": "Engelleme nedeni yazmalısın."}), 400
            with ACCOUNTS_LOCK:
                ACCOUNTS.setdefault("blocked_emails", {})[email] = {"reason": reason, "time": int(time.time()), "by": who}
                _save_accounts()
            _soc_log(who, "E-posta engelleme", email + " — " + reason)
        elif action == "unblock_email":
            email = str(data.get("email", "")).strip().lower()
            if not email:
                return jsonify({"ok": False, "error": "E-posta boş olamaz."}), 400
            with ACCOUNTS_LOCK:
                ACCOUNTS.setdefault("blocked_emails", {}).pop(email, None)
                _save_accounts()
            _soc_log(who, "E-posta engeli kaldırma", email)
        elif action == "reset_password":
            return jsonify({"ok": False, "error": "SoC şifre değiştiremez."}), 403
        else:
            return jsonify({"ok": False, "error": "Bilinmeyen işlem."}), 400
    return jsonify({"ok": True})


# --------------------------------------------------------------------------
# Cloudflared tüneli: sunucu her başlarken indirir, başlatır, adresi yazar
# --------------------------------------------------------------------------

CLOUDFLARED_TXT = os.path.join(BASE_DIR, "cloudflared.txt")
CLOUDFLARED_BIN = os.path.join(BASE_DIR, "cloudflared")


def _cloudflared_url():
    machine = platform.machine().lower()
    if machine in ("aarch64", "arm64"):
        return "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-arm64"
    if machine.startswith("armv7") or machine == "arm":
        return "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-arm"
    return "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"


def _download_cloudflared():
    url = _cloudflared_url()
    req = urllib.request.Request(url, headers={"User-Agent": "kozmik-satranc"})
    tmp = CLOUDFLARED_BIN + ".tmp"
    with urllib.request.urlopen(req, timeout=90) as resp, open(tmp, "wb") as fh:
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            fh.write(chunk)
    os.chmod(tmp, 0o755)
    os.replace(tmp, CLOUDFLARED_BIN)


def _write_cloudflared_txt(text):
    try:
        # Önce dosyanın içini temizle ("w"), sonra adresi yaz.
        with open(CLOUDFLARED_TXT, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    except Exception:
        pass


def _cloudflared_worker():
    try:
        with open(CLOUDFLARED_TXT, "w", encoding="utf-8") as fh:
            fh.write("")
    except Exception:
        pass
    while True:
        try:
            _download_cloudflared()
            print("[cloudflared] İndirildi.", flush=True)
        except Exception as exc:
            print(f"[cloudflared] İndirilemedi: {exc}", flush=True)
        if not os.path.isfile(CLOUDFLARED_BIN):
            time.sleep(15)
            continue
        try:
            proc = subprocess.Popen(
                [CLOUDFLARED_BIN, "tunnel", "--url", f"http://127.0.0.1:{PORT}", "--protocol", "http2", "--no-autoupdate"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
            )
            got_url = False
            for line in proc.stdout:
                line = line.rstrip()
                if line:
                    print("[cloudflared] " + line, flush=True)
                match = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
                if match and not got_url:
                    got_url = True
                    _write_cloudflared_txt(match.group(0))
                    print("[cloudflared] Adres cloudflared.txt dosyasına yazıldı: " + match.group(0), flush=True)
            proc.wait()
        except Exception as exc:
            print(f"[cloudflared] Çalıştırılamadı: {exc}", flush=True)
        time.sleep(5)


def start_cloudflared():
    threading.Thread(target=_cloudflared_worker, daemon=True).start()


@app.errorhandler(404)
def not_found(_error):
    if request.path.startswith("/api/"):
        return jsonify({"ok": False, "error": "Bu yörüngede bir şey yok."}), 404
    return render_template("index.html"), 404


if __name__ == "__main__":
    print(f"Şablon klasörü: {TEMPLATE_DIR}")
    print(f"Statik klasör : {STATIC_DIR}")
    for _name in ("index.html", "board.html", "admin.html", "blocked.html", "board.js", "admin.js", "account.js", "mega.py", "enhanced.py"):
        if not find_file(_name):
            print(f"UYARI: {_name} bulunamadı! Dosyayı app.py ile aynı yere yükle.")
    ensure_reaper()
    _tunnel_flag = os.environ.get("KS_CLOUDFLARED", "1" if PORT == 50016 else "0")
    if _tunnel_flag == "1":
        start_cloudflared()
    print(f"Kozmik Satranç {PORT} portunda açılıyor...")
    app.run(host="0.0.0.0", port=PORT, debug=False, threaded=True)