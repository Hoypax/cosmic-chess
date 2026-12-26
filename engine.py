"""Satranç motoru: değerlendirme, arama, bot seviyeleri ve koç (Ron) analizi."""
import random
import threading
import time

import chess

MATE = 100000
INF = 10 ** 9

VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}

NAMES_TR = {
    chess.PAWN: "Piyon",
    chess.KNIGHT: "At",
    chess.BISHOP: "Fil",
    chess.ROOK: "Kale",
    chess.QUEEN: "Vezir",
    chess.KING: "Şah",
}

SYMBOLS = {
    chess.PAWN: "♟",
    chess.KNIGHT: "♞",
    chess.BISHOP: "♝",
    chess.ROOK: "♜",
    chess.QUEEN: "♛",
    chess.KING: "♚",
}

# Taş-kare tabloları (8. sıra en üstte, beyaz bakışıyla).
PST = {
    chess.PAWN: [
        0, 0, 0, 0, 0, 0, 0, 0,
        50, 50, 50, 50, 50, 50, 50, 50,
        10, 10, 20, 30, 30, 20, 10, 10,
        5, 5, 10, 25, 25, 10, 5, 5,
        0, 0, 0, 20, 20, 0, 0, 0,
        5, -5, -10, 0, 0, -10, -5, 5,
        5, 10, 10, -20, -20, 10, 10, 5,
        0, 0, 0, 0, 0, 0, 0, 0,
    ],
    chess.KNIGHT: [
        -50, -40, -30, -30, -30, -30, -40, -50,
        -40, -20, 0, 0, 0, 0, -20, -40,
        -30, 0, 10, 15, 15, 10, 0, -30,
        -30, 5, 15, 20, 20, 15, 5, -30,
        -30, 0, 15, 20, 20, 15, 0, -30,
        -30, 5, 10, 15, 15, 10, 5, -30,
        -40, -20, 0, 5, 5, 0, -20, -40,
        -50, -40, -30, -30, -30, -30, -40, -50,
    ],
    chess.BISHOP: [
        -20, -10, -10, -10, -10, -10, -10, -20,
        -10, 0, 0, 0, 0, 0, 0, -10,
        -10, 0, 5, 10, 10, 5, 0, -10,
        -10, 5, 5, 10, 10, 5, 5, -10,
        -10, 0, 10, 10, 10, 10, 0, -10,
        -10, 10, 10, 10, 10, 10, 10, -10,
        -10, 5, 0, 0, 0, 0, 5, -10,
        -20, -10, -10, -10, -10, -10, -10, -20,
    ],
    chess.ROOK: [
        0, 0, 0, 0, 0, 0, 0, 0,
        5, 10, 10, 10, 10, 10, 10, 5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        -5, 0, 0, 0, 0, 0, 0, -5,
        0, 0, 0, 5, 5, 0, 0, 0,
    ],
    chess.QUEEN: [
        -20, -10, -10, -5, -5, -10, -10, -20,
        -10, 0, 0, 0, 0, 0, 0, -10,
        -10, 0, 5, 5, 5, 5, 0, -10,
        -5, 0, 5, 5, 5, 5, 0, -5,
        0, 0, 5, 5, 5, 5, 0, -5,
        -10, 5, 5, 5, 5, 5, 0, -10,
        -10, 0, 5, 0, 0, 0, 0, -10,
        -20, -10, -10, -5, -5, -10, -10, -20,
    ],
    chess.KING: [
        -50, -40, -30, -20, -20, -30, -40, -50,
        -30, -20, -10, 0, 0, -10, -20, -30,
        -30, -10, 20, 30, 30, 20, -10, -30,
        -30, -10, 30, 40, 40, 30, -10, -30,
        -30, -10, 30, 40, 40, 30, -10, -30,
        -30, -10, 20, 30, 30, 20, -10, -30,
        -30, -30, 0, 0, 0, 0, -30, -30,
        -50, -30, -30, -30, -30, -30, -30, -50,
    ],
}
# Kral tablosu: oyun sonu için biraz daha aktif bir tablo kullanılır.
KING_END = [
    -50, -40, -30, -20, -20, -30, -40, -50,
    -30, -20, -10, 0, 0, -10, -20, -30,
    -30, -10, 20, 30, 30, 20, -10, -30,
    -30, -10, 30, 40, 40, 30, -10, -30,
    -30, -10, 30, 40, 40, 30, -10, -30,
    -30, -10, 20, 30, 30, 20, -10, -30,
    -30, -30, 0, 0, 0, 0, -30, -30,
    -50, -30, -30, -30, -30, -30, -30, -50,
]
KING_MID = [
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -20, -30, -30, -40, -40, -30, -30, -20,
    -10, -20, -20, -20, -20, -20, -20, -10,
    20, 20, 0, 0, 0, 0, 20, 20,
    20, 30, 10, 0, 0, 10, 30, 20,
]


class _Timeout(Exception):
    pass


def evaluate(board):
    """Beyaz açısından materyal + taş-kare puanı (santipiyon)."""
    if board.is_checkmate():
        return -MATE if board.turn == chess.WHITE else MATE
    if board.is_stalemate() or board.is_insufficient_material():
        return 0
    score = 0
    pawn_files = {chess.WHITE: [0] * 8, chess.BLACK: [0] * 8}
    bishops = {chess.WHITE: 0, chess.BLACK: 0}
    material = 0
    for square in chess.SQUARES:
        piece = board.piece_at(square)
        if piece is None:
            continue
        kind = piece.piece_type
        if kind != chess.KING:
            material += VALUES[kind]
        if kind == chess.PAWN:
            pawn_files[piece.color][chess.square_file(square)] += 1
        elif kind == chess.BISHOP:
            bishops[piece.color] += 1
    endgame = material <= 1300
    for square in chess.SQUARES:
        piece = board.piece_at(square)
        if piece is None:
            continue
        kind = piece.piece_type
        if kind == chess.KING:
            table = KING_END if endgame else KING_MID
        else:
            table = PST[kind]
        color = piece.color
        r = chess.square_rank(square)
        f = chess.square_file(square)
        idx = ((7 - r) if color == chess.WHITE else r) * 8 + f
        value = VALUES[kind] + table[idx]
        score += value if color == chess.WHITE else -value
    for color in (chess.WHITE, chess.BLACK):
        sign = 1 if color == chess.WHITE else -1
        if bishops[color] >= 2:
            score += sign * 30
        for f in range(8):
            count = pawn_files[color][f]
            if count > 1:
                score -= sign * 15 * (count - 1)
            if count and not (f > 0 and pawn_files[color][f - 1]) and not (f < 7 and pawn_files[color][f + 1]):
                score -= sign * 12
    return int(score)


def _eval_rel(board):
    return evaluate(board) if board.turn == chess.WHITE else -evaluate(board)


def _ordered(board, moves):
    def key(move):
        score = 0
        if move.promotion:
            score += 800
        if board.is_capture(move):
            victim = board.piece_at(move.to_square)
            attacker = board.piece_at(move.from_square)
            if victim is not None:
                score += 10 * VALUES[victim.piece_type]
            if attacker is not None:
                score -= VALUES[attacker.piece_type]
        if board.gives_check(move):
            score += 60
        return -score
    return sorted(moves, key=key)


def _quiesce(board, alpha, beta, deadline, depth):
    if time.monotonic() > deadline:
        raise _Timeout
    stand = _eval_rel(board)
    if depth <= 0:
        return stand
    if stand >= beta:
        return beta
    if stand > alpha:
        alpha = stand
    moves = [m for m in board.legal_moves if board.is_capture(m) or m.promotion]
    for move in _ordered(board, moves):
        board.push(move)
        try:
            score = -_quiesce(board, -beta, -alpha, deadline, depth - 1)
        finally:
            board.pop()
        if score >= beta:
            return beta
        if score > alpha:
            alpha = score
    return alpha


# Hash (transpozisyon tablosu): botun cfg["hash_mb"] degerine gore sinirlanir.
# Python sozlugu kullandigimiz icin giris basina bellek kabaca tahmin edilir;
# tablo dolunca temizlenir. Her bot is parcacigi kendi tablosunu kullanir.
HASH_DEFAULT_MB = 64
HASH_ENTRY_BYTES = 320
_TT_LOCAL = threading.local()


def _tt_prepare(hash_mb):
    mb = max(1, int(hash_mb or HASH_DEFAULT_MB))
    max_entries = max(1024, int(mb * 1024 * 1024 / HASH_ENTRY_BYTES))
    state = getattr(_TT_LOCAL, "state", None)
    if state is None or state["max"] != max_entries:
        state = {"table": {}, "max": max_entries, "mb": mb, "hits": 0, "stores": 0}
        _TT_LOCAL.state = state
    return state


def _tt_current():
    state = getattr(_TT_LOCAL, "state", None)
    if state is None:
        state = _tt_prepare(HASH_DEFAULT_MB)
    return state


def _negamax(board, depth, alpha, beta, deadline, ply):
    if time.monotonic() > deadline:
        raise _Timeout
    if board.is_checkmate():
        return -MATE + ply
    if board.is_stalemate() or board.is_insufficient_material() or board.is_fifty_moves():
        return 0
    if depth <= 0:
        return _quiesce(board, alpha, beta, deadline, 2)
    tt = _tt_current()
    key = board._transposition_key()
    entry = tt["table"].get(key)
    if entry is not None and entry[0] >= depth:
        _, cached, flag = entry
        if flag == 0 or (flag == 1 and cached >= beta) or (flag == 2 and cached <= alpha):
            tt["hits"] += 1
            return cached
    alpha_orig = alpha
    moves = _ordered(board, list(board.legal_moves))
    if not moves:
        return 0
    best = -INF
    for move in moves:
        board.push(move)
        try:
            value = -_negamax(board, depth - 1, -beta, -alpha, deadline, ply + 1)
        finally:
            board.pop()
        if value > best:
            best = value
        if best > alpha:
            alpha = best
        if alpha >= beta:
            break
    if len(tt["table"]) >= tt["max"]:
        tt["table"].clear()
    if best <= alpha_orig:
        flag = 2  # ust sinir
    elif best >= beta:
        flag = 1  # alt sinir
    else:
        flag = 0  # kesin
    tt["table"][key] = (depth, best, flag)
    tt["stores"] += 1
    return best


def search(board, depth=2, budget=0.6):
    """En iyi hamleyi ve sıradaki taraf açısından puanı döndürür."""
    moves = _ordered(board, list(board.legal_moves))
    if not moves:
        return None, 0
    deadline = time.monotonic() + budget
    best_move = moves[0]
    best_score = -INF
    alpha = -INF
    try:
        for move in moves:
            board.push(move)
            try:
                value = -_negamax(board, depth - 1, -INF, -alpha, deadline, 1)
            finally:
                board.pop()
            if alpha > -INF and value <= alpha:
                continue
            if value > best_score:
                best_score = value
                best_move = move
            if value > alpha:
                alpha = value
    except _Timeout:
        # Süre doldu: o ana kadar bulunan en iyi hamle kullanılır.
        pass
    if best_score == -INF:
        best_score = 0
    return best_move, best_score


def _root_scores(board, moves, depth, deadline, out):
    """Kesin puanı olan kök hamleleri out listesine ekler. Süre dolarsa _Timeout.

    Alfa-budamada bir hamle mevcut en iyinin altında kalırsa değeri kesin değil
    (sadece üst sınır) olur; bu hamleler aday havuzuna eklenmez.
    """
    alpha = -INF
    for move in moves:
        if time.monotonic() > deadline:
            raise _Timeout
        board.push(move)
        try:
            value = -_negamax(board, depth - 1, -INF, -alpha, deadline, 1)
        finally:
            board.pop()
        if alpha > -INF and value <= alpha:
            continue
        out.append((move, value))
        if value > alpha:
            alpha = value


# Pozisyon sınıfları: ilk değerlendirme sonucu (botun bakışıyla santipiyon)
# pozisyonun ne kadar kolay/zor olduğunu belirler.
# think_max: en fazla düşünme süresi (saniye, baştan itibaren)
# eval_max : en fazla değerlendirme süresi (saniye, bulunan hamleler arasından en iyisini seçme)
DIFFICULTY_CLASSES = [
    {"key": "E+", "label": "Çok kolay", "min_score": 300,  "think_max": 20.0,  "eval_max": 10.0},
    {"key": "E",  "label": "Kolay",      "min_score": 100,  "think_max": 30.0,  "eval_max": 10.0},
    {"key": "N",  "label": "Normal",     "min_score": -100, "think_max": 50.0,  "eval_max": 20.0},
    {"key": "H",  "label": "Zor",        "min_score": -300, "think_max": 90.0,  "eval_max": 30.0},
    {"key": "H+", "label": "Çok zor",    "min_score": None, "think_max": 120.0, "eval_max": 40.0},
]

PROBE_MAX = 2.0  # ilk durum değerlendirmesi en fazla bu kadar sürer


def classify_position(score):
    """Pozisyon puanına göre E+ / E / N / H / H+ sınıfını döndürür."""
    for cls in DIFFICULTY_CLASSES:
        if cls["min_score"] is None or score >= cls["min_score"]:
            return cls
    return DIFFICULTY_CLASSES[-1]


def think(board, config, log=None):
    """Süre yönetimli düşünme.

    1) İlk en fazla 2 saniyede pozisyonun iyi mi kötü mü olduğunu hesaplar,
       buna göre E+ / E / N / H / H+ sınıfını seçer.
    2) Sınıfın düşünme süresi dolana kadar daha derin hamleler arar.
    3) Sınıfın değerlendirme süresi içinde, bulduğu hamleler arasından
       en iyisini seçer (gerekirse bu süreyi daha derine bakmak için kullanır).

    Süreler maksimumdur; iş erken biterse erken döner.
    """
    moves = _ordered(board, list(board.legal_moves))
    if not moves:
        return None, 0, None

    say = log if log else (lambda _msg: None)
    start = time.monotonic()
    tt = _tt_prepare(config.get("hash_mb", HASH_DEFAULT_MB))
    max_depth = max(1, int(config.get("depth", 2)))
    probe_depth = min(2, max_depth)

    # 1) İlk değerlendirme: en fazla 2 saniye
    probe = []
    probe_complete = True
    try:
        _root_scores(board, moves, probe_depth, start + PROBE_MAX, probe)
    except _Timeout:
        probe_complete = False
    probe_score = max((v for _, v in probe), default=None)
    if probe_score is None:
        probe_score = _eval_rel(board)
    cls = classify_position(probe_score)
    say(
        f"İlk değerlendirme: {probe_score:+d} santipiyon → sınıf {cls['key']} "
        f"({cls['label']}) | düşünce max {cls['think_max']:.0f} sn, "
        f"değerlendirme max {cls['eval_max']:.0f} sn "
        f"[{time.monotonic() - start:.2f} sn]"
    )

    # 2) Düşünme: sınıfın süresi dolana kadar iteratif derinleştirme
    pool = list(probe)
    best_depth = probe_depth if probe_complete else 0
    think_deadline = start + cls["think_max"]
    total_deadline = start + cls["think_max"] + cls["eval_max"]
    depth = probe_depth + 1
    while depth <= max_depth and time.monotonic() < think_deadline:
        out = []
        try:
            _root_scores(board, moves, depth, think_deadline, out)
        except _Timeout:
            say(f"Derinlik {depth}: süre doldu, önceki sonuçlar kullanılacak.")
            depth = max_depth + 1
            break
        pool = out
        best_depth = depth
        top_move, top_score = max(out, key=lambda item: item[1])
        say(
            f"Derinlik {depth}: en iyi hamle {board.san(top_move)} "
            f"({top_score:+d} santipiyon) [{time.monotonic() - start:.2f} sn]"
        )
        depth += 1

    think_seconds = time.monotonic() - start

    # 3) Değerlendirme: kalan değerlendirme süresi içinde daha derine bak,
    #    sonra bulunan hamleler arasından en iyisini seç.
    eval_start = time.monotonic()
    while depth <= max_depth and time.monotonic() < total_deadline:
        out = []
        try:
            _root_scores(board, moves, depth, total_deadline, out)
        except _Timeout:
            break
        pool = out
        best_depth = depth
        top_move, top_score = max(out, key=lambda item: item[1])
        say(
            f"Değerlendirme derinliği {depth}: en iyi {board.san(top_move)} "
            f"({top_score:+d} santipiyon) [{time.monotonic() - start:.2f} sn]"
        )
        depth += 1

    if not pool:
        pool = list(probe)
    best_score = max(v for _, v in pool)
    spread = max(0, int(config.get("spread", 10)))
    finalists = [(m, v) for m, v in pool if v >= best_score - spread]
    if not finalists:
        finalists = [(m, v) for m, v in pool if v == best_score]
    chosen_move, chosen_score = random.choice(finalists)
    eval_seconds = time.monotonic() - eval_start

    say(
        f"Değerlendirme: {len(pool)} hamle içinden {board.san(chosen_move)} seçildi "
        f"({chosen_score:+d} santipiyon) | düşünme {think_seconds:.2f} sn + "
        f"değerlendirme {eval_seconds:.2f} sn"
    )
    info = {
        "class": cls["key"],
        "label": cls["label"],
        "probe_score": probe_score,
        "depth": best_depth,
        "think_seconds": round(think_seconds, 3),
        "eval_seconds": round(eval_seconds, 3),
        "candidates": len(pool),
        "hash_mb": tt["mb"],
        "hash_entries": len(tt["table"]),
        "hash_hits": tt["hits"],
    }
    return chosen_move, chosen_score, info


def choose_move(board, config, log=None):
    """Bot hamlesi.

    config:
      depth   : arama derinliği
      random  : büyük hata (rastgele hamle) olasılığı
      spread  : en iyi hamleye göre kabul edilen puan aralığı (santipiyon)
      time    : (kullanılmıyor, süreyi sınıflar yönetir)
    """
    moves = list(board.legal_moves)
    if not moves:
        return None
    if random.random() < config.get("random", 0.0):
        if log:
            log("Rastgele hata payı: hamleyi içgüdüyle seçti.")
        return random.choice(moves)
    try:
        move, _score, _info = think(board, config, log=log)
    except _Timeout:
        move = None
    return move or random.choice(moves)


def search_moves(board, depth=2, budget=1.0):
    """Kök hamlelerin puanlarını döndürür: [(move, score), ...]."""
    moves = _ordered(board, list(board.legal_moves))
    out = []
    if not moves:
        return out
    deadline = time.monotonic() + budget
    try:
        _root_scores(board, moves, depth, deadline, out)
    except _Timeout:
        pass
    return out


def threat_report(board, color):
    """Renk için: tehdit altındaki taşlar ve vurulabilecek rakip taşlar."""
    mine, theirs = [], []
    for square in chess.SQUARES:
        piece = board.piece_at(square)
        if piece is None:
            continue
        attackers = board.attackers(not piece.color, square)
        if not attackers:
            continue
        defenders = board.attackers(piece.color, square)
        item = {
            "sq": chess.square_name(square),
            "name": NAMES_TR[piece.piece_type],
            "symbol": SYMBOLS[piece.piece_type],
            "color": "white" if piece.color == chess.WHITE else "black",
            "hanging": not defenders,
            "value": VALUES[piece.piece_type],
            "attackers": len(attackers),
        }
        if piece.color == color:
            mine.append(item)
        else:
            theirs.append(item)
    mine.sort(key=lambda i: (not i["hanging"], -i["value"]))
    theirs.sort(key=lambda i: -i["value"])
    return mine[:5], theirs[:4]


def hint(board, color, depth=2, budget=0.6):
    """Koç Ron için öneri + tehdit raporu + temel puan."""
    move, score = search(board, depth, budget)
    mine, theirs = threat_report(board, color)
    return {
        "best_uci": move.uci() if move else None,
        "best_san": board.san(move) if move else None,
        "best_from": chess.square_name(move.from_square) if move else None,
        "best_to": chess.square_name(move.to_square) if move else None,
        "score": score,
        "in_check": board.is_check(),
        "attacked": mine,
        "opportunities": theirs,
    }