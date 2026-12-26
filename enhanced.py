"""Güçlendirilmiş Satranç (Enhanced Chess).

Standart 8x8 tahta, iki kişi yüz yüze. Her 5 hamlede bir iki oyuncuya da
bir öge verilir. Öge şansları:

    Kalkan %20, Öfke İksiri %15, Işınlanma %15, Paralı Asker Teslimatı %10,
    Duvar Ustaları %10, Sihirli Ayna %10, Kraliyet Korumaları %7,
    Zemheri Büyüsü %7, Köstebekler %5, Deus Vult %1

Öge türleri:
    Pasif      : Kalkan, Paralı Asker Teslimatı, Duvar Ustaları
                 (istenildiği zaman kullanılır, stoklanır)
    Aktif      : Öfke İksiri, Işınlanma, Zemheri Büyüsü, Sihirli Ayna, Deus Vult
                 (sıra sana geldiği an kullanmak zorundasın)
    Yarı aktif : Kraliyet Korumaları, Köstebekler
                 (Köstebekler sonraki ödüle kadar kullanılmazsa kaybolur,
                  Korumalar süreli ve birikebilir; sınır 20)
"""
import copy
import random

import chess

ITEM_TABLE = [
    ("shield", 20),
    ("rage", 15),
    ("teleport", 15),
    ("mercenary", 10),
    ("walls", 10),
    ("mirror", 10),
    ("guards", 7),
    ("freeze", 7),
    ("moles", 5),
    ("deus", 1),
]

ITEM_NAME = {
    "shield": "Kalkan",
    "rage": "Öfke İksiri",
    "teleport": "Işınlanma",
    "mercenary": "Paralı Asker Teslimatı",
    "walls": "Duvar Ustaları",
    "mirror": "Sihirli Ayna",
    "guards": "Kraliyet Korumaları",
    "freeze": "Zemheri Büyüsü",
    "moles": "Köstebekler",
    "deus": "Deus Vult",
}

ITEM_ICON = {
    "shield": "🛡️",
    "rage": "😡",
    "teleport": "🌀",
    "mercenary": "🪙",
    "walls": "🧱",
    "mirror": "🪞",
    "guards": "🛡",
    "freeze": "❄️",
    "moles": "🦫",
    "deus": "✝️",
}

ITEM_CATEGORY = {
    "shield": "passive",
    "mercenary": "passive",
    "walls": "passive",
    "rage": "active",
    "teleport": "active",
    "freeze": "active",
    "mirror": "active",
    "deus": "active",
    "guards": "semi",
    "moles": "semi",
}

ACTIVE_KEYS = ["rage", "deus", "mirror", "freeze", "teleport"]
MINOR_KEYS = ["r", "b", "n"]  # Paralı asker: piyon kaldırıldı

PROMO = {"q": chess.QUEEN, "r": chess.ROOK, "b": chess.BISHOP, "n": chess.KNIGHT}
PIECE_CHAR = {"q": chess.QUEEN, "r": chess.ROOK, "b": chess.BISHOP, "n": chess.KNIGHT, "p": chess.PAWN}
RUS_NAMES = {"r": "Kale", "p": "Piyon", "b": "Fil", "n": "At"}

# Şah tehdidi puanları. Kalkan, toplam tehdit 5'in altındaysa şahı korur.
# At / fil 3, piyon 1, kale 5, vezir 9, Koruma 3 puandır.
# İki at/fil birlikte 6 eder ve kalkanı deler. Kale veya vezir tek başına deler.
THREAT_VALUE = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}
GUARD_THREAT = 3
SHIELD_LIMIT = 5
ITEM_EVERY = 5
MOLES_COUNT = 2
GUARD_WINDOW_MAX = 20
GUARD_GRANT_WINDOW = 10
GUARD_GRANT_LEFT = 3
WALL_LIFE = 10
CLONE_LIFE = 3

KING_DIRS = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]
ORTHO = [(1, 0), (-1, 0), (0, 1), (0, -1)]
DIAG = [(1, 1), (1, -1), (-1, 1), (-1, -1)]
KNIGHT_DIRS = [(1, 2), (2, 1), (-1, 2), (-2, 1), (1, -2), (2, -1), (-1, -2), (-2, -1)]


def other(color):
    return "b" if color == "w" else "w"


def _bc(color):
    return chess.WHITE if color == "w" else chess.BLACK


def _inb(f, r):
    return 0 <= f < 8 and 0 <= r < 8


def _fivefold(board):
    fn = getattr(board, "is_fivefold_repetition", None)
    return bool(fn()) if fn else False


def _seventyfive(board):
    fn = getattr(board, "is_seventyfive_moves", None)
    return bool(fn()) if fn else False


class Enhanced:
    def __init__(self):
        self.board = chess.Board()
        self.turn = "w"
        self.ply = 0
        self.shield = {"w": False, "b": False}
        self.rage_armed = {"w": False, "b": False}
        self.rage_extra = {"w": None, "b": None}
        self.guards = {"w": [], "b": []}
        self.guard_window = {"w": 0, "b": 0}
        self.guard_left = {"w": 0, "b": 0}
        self.deus = {"w": 0, "b": 0}
        self.moles = {"w": 0, "b": 0}
        # Pasif stok
        self.stock = {"w": {"mercenary": 0, "walls": 0}, "b": {"mercenary": 0, "walls": 0}}
        # Aktif el (her biri tek kullanımlık)
        self.active = {c: {k: 0 for k in ACTIVE_KEYS} for c in ("w", "b")}
        self.mercenary_squares = {}      # kare -> renk (🪙 ikonu için)
        self.walls = []                  # [{"squares": [3 kare], "left": 10}]
        self.freezes = {"w": {}, "b": {}}  # mağdur renk -> {kare: kalan rakip turu}
        self.clones = {"w": [], "b": []}   # [{"sq":.., "kind":.., "left":3, "new":True}]
        self.log = []
        self.stack = []
        self.recent = None
        self.result = None  # {"winner": "w"/"b"/None, "reason": str}
        self.last_meta = {}

    # ------------------------------------------------------------------
    # Küçük yardımcılar
    # ------------------------------------------------------------------
    def _log(self, color, item, name, icon, kind):
        self.log.append({
            "ply": self.ply,
            "color": color,
            "item": item,
            "name": name,
            "icon": icon,
            "kind": kind,
        })
        self.log = self.log[-80:]

    def _wall_set(self):
        out = set()
        for w in self.walls:
            out.update(w["squares"])
        return out

    def _clone_map(self):
        out = {}
        for c in ("w", "b"):
            for cl in self.clones[c]:
                out[cl["sq"]] = {"c": c, "kind": cl["kind"], "left": cl["left"], "new": cl.get("new", False)}
        return out

    def _frozen(self, color, sq_name):
        return self.freezes[color].get(sq_name, 0) > 0

    def clone_at(self, sq_name):
        for c in ("w", "b"):
            for cl in self.clones[c]:
                if cl["sq"] == sq_name:
                    return cl
        return None

    # ------------------------------------------------------------------
    # Saldırı / şah
    # ------------------------------------------------------------------
    def attack_value(self, sq_name, by):
        """by tarafının sq_name karesine toplam tehdit puanı (duvar ve klonlar dahil)."""
        try:
            target = chess.parse_square(sq_name)
        except ValueError:
            return 0
        tf, tr = chess.square_file(target), chess.square_rank(target)
        by_board = _bc(by)
        target_sq = target
        walls = self._wall_set()
        guards_all = set(self.guards["w"]) | set(self.guards["b"])
        clone_map = self._clone_map()
        total = 0

        # Piyon
        pd = 1 if by == "w" else -1
        for df in (-1, 1):
            f, r = tf + df, tr - pd
            if _inb(f, r):
                p = self.board.piece_at(chess.square(f, r))
                if p is not None and p.color == by_board and p.piece_type == chess.PAWN:
                    total += THREAT_VALUE[chess.PAWN]

        # At
        for df, dr in KNIGHT_DIRS:
            f, r = tf + df, tr + dr
            if _inb(f, r):
                p = self.board.piece_at(chess.square(f, r))
                if p is not None and p.color == by_board and p.piece_type == chess.KNIGHT:
                    total += THREAT_VALUE[chess.KNIGHT]

        # Ayna klonları: at, piyon ve kayan taşlar
        for cl in self.clones[by]:
            try:
                csq = chess.parse_square(cl["sq"])
            except ValueError:
                continue
            cf, cr = chess.square_file(csq), chess.square_rank(csq)
            kind = cl["kind"]
            if kind == "n":
                if (tf - cf, tr - cr) in KNIGHT_DIRS:
                    total += THREAT_VALUE[chess.KNIGHT]
            elif kind == "p":
                # beyaz piyon yukarı (+r) ilerler, aşağıdaki kareyi tehdit eder
                attack_row = cr + (1 if by == "w" else -1)
                if tr == attack_row and abs(tf - cf) == 1:
                    total += THREAT_VALUE[chess.PAWN]

        # Kayan taşlar (kale, fil, vezir) + klonları. Klonlar şeffaftır.
        for dirs, kinds, clone_kinds in (
            (ORTHO, (chess.ROOK, chess.QUEEN), ("r", "q")),
            (DIAG, (chess.BISHOP, chess.QUEEN), ("b", "q")),
        ):
            for df, dr in dirs:
                f, r = tf + df, tr + dr
                while _inb(f, r):
                    name = chess.square_name(chess.square(f, r))
                    if name in walls:
                        break
                    if name in guards_all:
                        break  # Koruma bir taştır; hattı keser.
                    cl = clone_map.get(name)
                    if cl is not None:
                        if cl["c"] == by and cl["kind"] in clone_kinds:
                            total += THREAT_VALUE[PIECE_CHAR[cl["kind"]]]
                        f += df
                        r += dr
                        continue
                    p = self.board.piece_at(chess.square(f, r))
                    if p is not None:
                        if p.color == by_board and p.piece_type in kinds:
                            total += THREAT_VALUE[p.piece_type]
                        break
                    f += df
                    r += dr

        # Kraliyet Korumaları komşu her taşı tehdit eder; rakip şahı hariç.
        target_piece = self.board.piece_at(target_sq)
        if target_piece is None or target_piece.piece_type != chess.KING:
            for gsq in self.guards[by]:
                g = chess.parse_square(gsq)
                if max(abs(chess.square_file(g) - tf), abs(chess.square_rank(g) - tr)) == 1:
                    total += GUARD_THREAT
        return total

    def attacked(self, sq_name, by):
        return self.attack_value(sq_name, by) > 0

    def defended(self, sq_name, color):
        """sq_name karesindeki taş 'color' tarafından korunuyor mu?"""
        return self.attack_value(sq_name, color) > 0

    def _raw_check(self, color):
        king = self.board.king(_bc(color))
        if king is None:
            return False
        return self.attack_value(chess.square_name(king), other(color)) > 0

    def in_check(self, color):
        """Gerçek şah tehdidi. Kalkan varsa 5 puanın altındaki tehditler işlemez."""
        king = self.board.king(_bc(color))
        if king is None:
            return False
        value = self.attack_value(chess.square_name(king), other(color))
        if value <= 0:
            return False
        if self.shield[color] and value < SHIELD_LIMIT:
            return False
        return True

    def checking_squares(self, color):
        """color'un şahına tehdit eden bütün taşların/korumaların kareleri."""
        king = self.board.king(_bc(color))
        if king is None:
            return []
        out = []
        by = _bc(other(color))
        for sq in self.board.attackers(by, king):
            p = self.board.piece_at(sq)
            if p is not None and p.piece_type in (chess.BISHOP, chess.ROOK, chess.QUEEN) and self._ray_blocked(sq, king):
                continue  # Arada duvar ya da Koruma var; bu taş şahı tehdit etmiyor.
            name = chess.square_name(sq)
            if name not in out:
                out.append(name)
        opp = other(color)
        for cl in self.clones[opp]:
            if cl["sq"] not in out and self._clone_attacks(opp, cl, king):
                out.append(cl["sq"])
        for gsq in self.guards[opp]:
            if gsq not in out and self._guard_attacks(gsq, king):
                out.append(gsq)
        return out

    def _ray_blocked(self, from_sq, to_sq):
        """from_sq -> to_sq arasında (uçlar hariç) duvar veya Koruma var mı?"""
        if not self.walls and not self.guards["w"] and not self.guards["b"]:
            return False
        blocks = self._wall_set() | set(self.guards["w"]) | set(self.guards["b"])
        return self._path_has_wall(from_sq, to_sq, blocks)

    def _clone_attacks(self, clone_color, cl, target_sq):
        """Ayna klonu target_sq karesini tehdit ediyor mu? (duvar ve klonlar şeffaf)"""
        try:
            csq = chess.parse_square(cl["sq"])
        except ValueError:
            return False
        if csq == target_sq:
            return False
        tf, tr = chess.square_file(target_sq), chess.square_rank(target_sq)
        cf, cr = chess.square_file(csq), chess.square_rank(csq)
        kind = cl["kind"]
        if kind == "n":
            return (tf - cf, tr - cr) in KNIGHT_DIRS
        if kind == "p":
            return tr == cr + (1 if clone_color == "w" else -1) and abs(tf - cf) == 1
        if kind == "k":
            return max(abs(tf - cf), abs(tr - cr)) == 1
        dfs = []
        if kind in ("r", "q"):
            dfs += ORTHO
        if kind in ("b", "q"):
            dfs += DIAG
        walls = self._wall_set()
        guards_all = set(self.guards["w"]) | set(self.guards["b"])
        clones = self._clone_map()
        for df, dr in dfs:
            f, r = cf + df, cr + dr
            while _inb(f, r):
                if f == tf and r == tr:
                    return True
                name = chess.square_name(chess.square(f, r))
                if name in walls:
                    break
                if name in guards_all:
                    break
                if name not in clones and self.board.piece_at(chess.square(f, r)) is not None:
                    break
                f += df
                r += dr
        return False

    def _guard_attacks(self, gsq, target_sq):
        g = chess.parse_square(gsq)
        if g == target_sq:
            return False
        return max(abs(chess.square_file(g) - chess.square_file(target_sq)),
                   abs(chess.square_rank(g) - chess.square_rank(target_sq))) == 1

    def _break_shield(self, color):
        """Kalkan 5 ve üzeri tehditle karşılaşınca kırılır."""
        if not self.shield[color]:
            return False
        king = self.board.king(_bc(color))
        if king is None:
            return False
        value = self.attack_value(chess.square_name(king), other(color))
        if value >= SHIELD_LIMIT:
            self.shield[color] = False
            self._log(color, "shield", "Kalkan kırıldı! Tehdit değeri 5'i geçti.", "💥", "break")
            return True
        return False

    # ------------------------------------------------------------------
    # Ögeler: olasılık ve dağıtım
    # ------------------------------------------------------------------
    def _weights(self, color):
        """Oyuncunun etkin öge ağırlıkları. Kalkan doluysa %20'si diğerlerine dağıtılır."""
        weights = {}
        for key, weight in ITEM_TABLE:
            if key == "shield" and self.shield[color]:
                continue
            weights[key] = float(weight)
        total = sum(weights.values()) or 1.0
        return {k: (v * 100.0 / total) for k, v in weights.items()}

    def _roll_item(self, color):
        weights = self._weights(color)
        keys = list(weights.keys())
        vals = [weights[k] for k in keys]
        return random.choices(keys, weights=vals, k=1)[0]

    def _grant(self, color, item):
        if item == "shield":
            self.shield[color] = True
        elif item == "rage":
            self.active[color]["rage"] += 1
        elif item == "teleport":
            self.active[color]["teleport"] += 1
        elif item == "mirror":
            self.active[color]["mirror"] += 1
        elif item == "freeze":
            self.active[color]["freeze"] += 1
        elif item == "deus":
            self.active[color]["deus"] += 1
        elif item == "mercenary":
            self.stock[color]["mercenary"] += 1
        elif item == "walls":
            self.stock[color]["walls"] += 1
        elif item == "guards":
            # Yarı aktif: süre birikir, üst sınır 20; artan kısım boşa gider.
            self.guard_window[color] = min(GUARD_WINDOW_MAX, self.guard_window[color] + GUARD_GRANT_WINDOW)
            self.guard_left[color] += GUARD_GRANT_LEFT
        elif item == "moles":
            # Sonraki ödüle kadar kullanılmayan köstebekler kaçar.
            self.moles[color] = MOLES_COUNT
        self._log(color, item, ITEM_NAME[item], ITEM_ICON[item], "grant")
        return item

    def _grant_round(self):
        items = {}
        for color in ("w", "b"):
            # Köstebekler: önceki ödülden kalanlar kullanılmadıysa kayboluyor.
            if self.moles[color] > 0:
                self._log(color, "moles", "Kullanılmayan köstebekler kaçtı.", "🦫", "break")
                self.moles[color] = 0
            items[color] = self._grant(color, self._roll_item(color))
        self.recent = {"ply": self.ply, "items": items}

    # ------------------------------------------------------------------
    # Aktif öge kullanım zorunluluğu
    # ------------------------------------------------------------------
    def _mirror_options(self, color):
        out = []
        walls = self._wall_set()
        clones = self._clone_map()
        guards = set(self.guards["w"]) | set(self.guards["b"])
        occ = set(clones.keys()) | guards | walls
        for sq in chess.SQUARES:
            p = self.board.piece_at(sq)
            if p is None or p.color != _bc(color) or p.piece_type == chess.KING:
                continue
            f, r = chess.square_file(sq), chess.square_rank(sq)
            for df, dr in KING_DIRS:
                ff, rr = f + df, r + dr
                if not _inb(ff, rr):
                    continue
                name = chess.square_name(chess.square(ff, rr))
                if self.board.piece_at(chess.square(ff, rr)) is not None:
                    continue
                if name in occ:
                    continue
                out.append((chess.square_name(sq), name))
        return out

    def _teleport_options(self, color):
        out = []
        walls = self._wall_set()
        clones = self._clone_map()
        guards = set(self.guards["w"]) | set(self.guards["b"])
        occ = set(clones.keys()) | guards | walls
        empties = []
        for sq in chess.SQUARES:
            name = chess.square_name(sq)
            if self.board.piece_at(sq) is None and name not in occ:
                empties.append(name)
        if not empties:
            return out
        opp = other(color)
        for sq in chess.SQUARES:
            p = self.board.piece_at(sq)
            if p is None or p.piece_type == chess.KING:
                continue
            frm = chess.square_name(sq)
            if p.color != _bc(color):
                # Rakip taşı: korunuyorsa ışınlanmaz.
                if self.defended(frm, opp):
                    continue
            for dst in empties:
                if self._teleport_legal(color, frm, dst):
                    out.append((frm, dst))
        return out

    def _teleport_usable(self, color):
        return self.active[color].get("teleport", 0) > 0 and bool(self._teleport_options(color))

    def _must_use(self, color):
        """Sırası gelen oyuncunun kullanmak zorunda olduğu aktif ögeler."""
        act = self.active[color]
        out = []
        if act.get("rage", 0) > 0:
            out.append("rage")
        if act.get("deus", 0) > 0:
            out.append("deus")
        if act.get("mirror", 0) > 0 and self._mirror_options(color):
            out.append("mirror")
        if act.get("freeze", 0) > 0 and self._freeze_targets(color):
            out.append("freeze")
        if act.get("teleport", 0) > 0 and self._teleport_options(color):
            out.append("teleport")
        return out

    def _freeze_targets(self, color):
        """Dondurabileceği rakip taş kareleri (vursa yeter; 3 hak için en az 1 taş yeter)."""
        opp = other(color)
        out = []
        for sq in chess.SQUARES:
            p = self.board.piece_at(sq)
            if p is not None and p.color == _bc(opp):
                out.append(chess.square_name(sq))
        for cl in self.clones[opp]:
            out.append(cl["sq"])
        return out

    # ------------------------------------------------------------------
    # Hamle üretimi
    # ------------------------------------------------------------------
    def _guard_targets(self, color, gsq):
        sq = chess.parse_square(gsq)
        f, r = chess.square_file(sq), chess.square_rank(sq)
        walls = self._wall_set()
        clones = self._clone_map()
        out = []
        for df, dr in KING_DIRS:
            ff, rr = f + df, r + dr
            if not _inb(ff, rr):
                continue
            name = chess.square_name(chess.square(ff, rr))
            if name in self.guards[color]:
                continue
            if name in walls or name in clones:
                continue
            piece = self.board.piece_at(chess.square(ff, rr))
            if piece is not None and piece.color == _bc(color):
                continue
            if piece is not None and piece.piece_type == chess.KING:
                continue  # Koruma rakip şahı yiyemez (şah yeme ayrıca kalkanla engellenebilir)
            out.append(name)
        return out

    def pseudo_moves(self, color=None, ignore_must=False):
        color = color or self.turn
        opp = other(color)
        if not ignore_must and self._must_use(color):
            return []  # Aktif öge kullanılmadan normal hamle yapılamaz.
        self.board.turn = _bc(color)
        moves = []
        own_guards = set(self.guards[color])
        opp_guards = set(self.guards[opp])
        walls = self._wall_set()
        clones = set(self._clone_map().keys())
        frozen = {sq for sq, c in self.freezes[color].items() if c > 0}
        opp_king_sq = self.board.king(_bc(opp))
        opp_king_name = chess.square_name(opp_king_sq) if opp_king_sq is not None else None
        shield_blocks_king = self.shield[opp]

        for mv in self.board.generate_pseudo_legal_moves():
            frm = chess.square_name(mv.from_square)
            dst = chess.square_name(mv.to_square)
            if frm in frozen:
                continue  # Zemheri: donmuş taş oynayamaz
            if dst in own_guards:
                continue  # kendi korumasının üstüne basılamaz
            if dst in walls:
                continue  # duvarın üstüne girilemez
            if dst in clones:
                continue  # ayna klonunun üstüne basılamaz; içinden geçilir
            if dst == opp_king_name and shield_blocks_king:
                continue  # kalkan, şahı yemeyi de engeller
            piece = self.board.piece_at(mv.from_square)
            ptype = piece.piece_type if piece is not None else None
            if ptype != chess.KNIGHT:
                if self._path_has_wall(mv.from_square, mv.to_square, walls | own_guards | opp_guards):
                    continue
            if dst in opp_guards:
                # piyon düz ilerleyerek korumayı yiyemez (sadece çapraz yer)
                if ptype == chess.PAWN and chess.square_file(mv.from_square) == chess.square_file(mv.to_square):
                    continue
            moves.append(("m", mv))

        # Piyonun çaprazındaki rakip korumayı yeme hamleleri
        if opp_guards:
            dirs = 1 if color == "w" else -1
            for sq in chess.SQUARES:
                p = self.board.piece_at(sq)
                if p is None or p.color != _bc(color) or p.piece_type != chess.PAWN:
                    continue
                if chess.square_name(sq) in frozen:
                    continue
                f, r = chess.square_file(sq), chess.square_rank(sq)
                nr = r + dirs
                if not (0 <= nr < 8):
                    continue
                for df in (-1, 1):
                    nf = f + df
                    if not (0 <= nf < 8):
                        continue
                    tgt_sq = chess.square(nf, nr)
                    tgt = chess.square_name(tgt_sq)
                    if tgt not in opp_guards:
                        continue
                    if self.board.piece_at(tgt_sq) is not None:
                        continue
                    if tgt in walls or tgt in clones:
                        continue
                    promo = chess.QUEEN if nr in (0, 7) else None
                    moves.append(("m", chess.Move(sq, tgt_sq, promotion=promo)))

        # Kraliyet Koruması hamleleri
        for gsq in list(self.guards[color]):
            for tgt in self._guard_targets(color, gsq):
                if tgt == opp_king_name and shield_blocks_king:
                    continue
                moves.append(("g", gsq, tgt))

        # Ayna klonu hamleleri: klon da sahibinin taşı gibi oynayabilir.
        for cl in list(self.clones[color]):
            moves.extend(self._clone_targets(color, cl))
        return moves

    def _clone_targets(self, color, cl):
        """Ayna klonunun gidebileceği kareler."""
        kind = cl["kind"]
        frm = cl["sq"]
        try:
            fsq = chess.parse_square(frm)
        except ValueError:
            return []
        if self._frozen(color, frm):
            return []
        f, r = chess.square_file(fsq), chess.square_rank(fsq)
        opp = other(color)
        walls = self._wall_set()
        own_guards = set(self.guards[color])
        opp_guards = set(self.guards[opp])
        clones = self._clone_map()
        opp_king_sq = self.board.king(_bc(opp))
        opp_king_name = chess.square_name(opp_king_sq) if opp_king_sq is not None else None
        shield_blocks_king = self.shield[opp]
        out = []

        def can_land(name):
            if name == frm or name in walls or name in own_guards or name in clones:
                return False
            if name == opp_king_name and shield_blocks_king:
                return False
            piece = self.board.piece_at(chess.parse_square(name))
            if piece is not None and piece.color == _bc(color):
                return False
            return True

        def add(name):
            if can_land(name):
                out.append(("c", frm, name))

        if kind == "n":
            for df, dr in KNIGHT_DIRS:
                ff, rr = f + df, r + dr
                if _inb(ff, rr):
                    add(chess.square_name(chess.square(ff, rr)))
            return out

        if kind == "p":
            d = 1 if color == "w" else -1
            start_rank = 1 if color == "w" else 6
            one = (f, r + d)
            if _inb(*one):
                one_name = chess.square_name(chess.square(*one))
                empty_one = (self.board.piece_at(chess.square(*one)) is None
                             and one_name not in walls and one_name not in own_guards
                             and one_name not in opp_guards and one_name not in clones)
                if empty_one:
                    out.append(("c", frm, one_name))
                    two = (f, r + 2 * d)
                    if r == start_rank and _inb(*two):
                        two_name = chess.square_name(chess.square(*two))
                        if (self.board.piece_at(chess.square(*two)) is None
                                and two_name not in walls and two_name not in own_guards
                                and two_name not in opp_guards and two_name not in clones):
                            out.append(("c", frm, two_name))
            for df in (-1, 1):
                tf, tr = f + df, r + d
                if not _inb(tf, tr):
                    continue
                name = chess.square_name(chess.square(tf, tr))
                if name in walls or name in own_guards or name in clones:
                    continue
                piece = self.board.piece_at(chess.square(tf, tr))
                if (piece is not None and piece.color == _bc(opp)) or name in opp_guards:
                    if name == opp_king_name and shield_blocks_king:
                        continue
                    out.append(("c", frm, name))
            return out

        dfs = []
        if kind in ("r", "q"):
            dfs += ORTHO
        if kind in ("b", "q"):
            dfs += DIAG
        for df, dr in dfs:
            ff, rr = f + df, r + dr
            while _inb(ff, rr):
                name = chess.square_name(chess.square(ff, rr))
                if name in walls:
                    break
                if name in own_guards:
                    break
                if name in clones:
                    ff += df
                    rr += dr
                    continue
                piece = self.board.piece_at(chess.square(ff, rr))
                if piece is not None:
                    if piece.color == _bc(opp):
                        add(name)
                    break
                if name in opp_guards:
                    add(name)
                    break
                out.append(("c", frm, name))
                ff += df
                rr += dr
        return out

    def _path_has_wall(self, frm_sq, to_sq, walls):
        if not walls:
            return False
        f1, r1 = chess.square_file(frm_sq), chess.square_rank(frm_sq)
        f2, r2 = chess.square_file(to_sq), chess.square_rank(to_sq)
        df, dr = f2 - f1, r2 - r1
        step_f = 0 if df == 0 else (1 if df > 0 else -1)
        step_r = 0 if dr == 0 else (1 if dr > 0 else -1)
        f, r = f1 + step_f, r1 + step_r
        guard = 0
        while (f, r) != (f2, r2) and guard < 10:
            if chess.square_name(chess.square(f, r)) in walls:
                return True
            f += step_f
            r += step_r
            guard += 1
        return False

    def _path_intermediate(self, frm_sq, to_sq):
        """frm ile to arasındaki (uçlar hariç) kare adları."""
        f1, r1 = chess.square_file(frm_sq), chess.square_rank(frm_sq)
        f2, r2 = chess.square_file(to_sq), chess.square_rank(to_sq)
        df, dr = f2 - f1, r2 - r1
        if df != 0 and dr != 0 and abs(df) != abs(dr):
            return []
        step_f = 0 if df == 0 else (1 if df > 0 else -1)
        step_r = 0 if dr == 0 else (1 if dr > 0 else -1)
        out = []
        f, r = f1 + step_f, r1 + step_r
        guard = 0
        while (f, r) != (f2, r2) and guard < 10:
            out.append(chess.square_name(chess.square(f, r)))
            f += step_f
            r += step_r
            guard += 1
        return out

    def _apply_raw(self, move, color):
        opp = other(color)
        if move[0] == "m":
            mv = move[1]
            own_piece = self.board.piece_at(mv.from_square)
            frm = chess.square_name(mv.from_square)
            dst = chess.square_name(mv.to_square)
            captured_clones = []
            if own_piece is not None and own_piece.piece_type in (chess.ROOK, chess.BISHOP, chess.QUEEN):
                # Ayna klonu: taşın içinden geçilerek yenir.
                for name in self._path_intermediate(mv.from_square, mv.to_square):
                    cl = self.clone_at(name)
                    if cl is not None and cl in self.clones[opp]:
                        self.clones[opp].remove(cl)
                        captured_clones.append(name)
            if dst in self.guards[opp]:
                self.guards[opp].remove(dst)
            if dst in self.mercenary_squares:
                self.mercenary_squares.pop(dst, None)
            if self.mercenary_squares.get(frm) == color:
                self.mercenary_squares.pop(frm, None)
                self.mercenary_squares[dst] = color
            self.board.push(mv)
            self.last_meta["captured_clones"] = captured_clones
            for name in captured_clones:
                self._log(color, "mirror", "Ayna klonu kırıldı: " + name, "🪞", "break")
            return
        if move[0] == "c":
            frm, dst = move[1], move[2]
            cl = None
            for c in self.clones[color]:
                if c["sq"] == frm:
                    cl = c
                    break
            if cl is None:
                return
            fsq = chess.parse_square(frm)
            tsq = chess.parse_square(dst)
            kind = cl["kind"]
            captured_clones = []
            if kind in ("r", "b", "q"):
                for name in self._path_intermediate(fsq, tsq):
                    c2 = self.clone_at(name)
                    if c2 is not None and c2 in self.clones[opp]:
                        self.clones[opp].remove(c2)
                        captured_clones.append(name)
            if dst in self.guards[opp]:
                self.guards[opp].remove(dst)
            if dst in self.mercenary_squares:
                self.mercenary_squares.pop(dst, None)
            target = self.board.piece_at(tsq)
            if target is not None and target.color == _bc(opp):
                self.board.remove_piece_at(tsq)
                if self.mercenary_squares.get(dst) == opp:
                    self.mercenary_squares.pop(dst, None)
            if kind == "p" and chess.square_rank(tsq) in (0, 7):
                self.clones[color].remove(cl)
                self._log(color, "mirror", "Piyon klonu son sıraya vardı ve kayboldu: " + dst, "🪞", "break")
            else:
                cl["sq"] = dst
            self.last_meta["captured_clones"] = captured_clones
            for name in captured_clones:
                self._log(color, "mirror", "Ayna klonu kırıldı: " + name, "🪞", "break")
            return
        _, src, dst = move
        self.guards[color].remove(src)
        if dst in self.guards[opp]:
            self.guards[opp].remove(dst)
        target = chess.parse_square(dst)
        if self.board.piece_at(target) is not None:
            self.board.remove_piece_at(target)
        if dst in self.mercenary_squares:
            self.mercenary_squares.pop(dst, None)
        self.guards[color].append(dst)

    def _backup(self):
        return {
            "board": self.board.copy(),
            "guards": {"w": list(self.guards["w"]), "b": list(self.guards["b"])},
            "mercenary_squares": dict(self.mercenary_squares),
            "walls": copy.deepcopy(self.walls),
            "clones": copy.deepcopy(self.clones),
            "freezes": copy.deepcopy(self.freezes),
            "log": list(self.log),
            "last_meta": dict(self.last_meta),
        }

    def _revert(self, bak):
        self.board = bak["board"]
        self.guards = bak["guards"]
        self.mercenary_squares = bak["mercenary_squares"]
        self.walls = bak["walls"]
        self.clones = bak["clones"]
        self.freezes = bak["freezes"]
        self.log = bak["log"]
        self.last_meta = bak["last_meta"]

    def _safe(self, move, color):
        bak = self._backup()
        self._apply_raw(move, color)
        ok = not self.in_check(color)
        self._revert(bak)
        return ok

    def legal_moves(self, color=None, ignore_must=False):
        color = color or self.turn
        return [m for m in self.pseudo_moves(color, ignore_must=ignore_must) if self._safe(m, color)]

    def legal_map(self, color=None):
        color = color or self.turn
        out = {}
        for move in self.legal_moves(color):
            if move[0] == "m":
                mv = move[1]
                src = chess.square_name(mv.from_square)
                dst = chess.square_name(mv.to_square)
            else:
                src, dst = move[1], move[2]
            out.setdefault(src, [])
            if dst not in out[src]:
                out[src].append(dst)
        return out

    # ------------------------------------------------------------------
    # Snapshot / geri alma
    # ------------------------------------------------------------------
    def _snapshot(self):
        return {
            "board": self.board.copy(),
            "turn": self.turn,
            "shield": dict(self.shield),
            "rage_armed": dict(self.rage_armed),
            "rage_extra": dict(self.rage_extra),
            "guards": {"w": list(self.guards["w"]), "b": list(self.guards["b"])},
            "guard_window": dict(self.guard_window),
            "guard_left": dict(self.guard_left),
            "deus": dict(self.deus),
            "moles": dict(self.moles),
            "stock": copy.deepcopy(self.stock),
            "active": copy.deepcopy(self.active),
            "mercenary_squares": dict(self.mercenary_squares),
            "walls": copy.deepcopy(self.walls),
            "freezes": copy.deepcopy(self.freezes),
            "clones": copy.deepcopy(self.clones),
            "ply": self.ply,
            "log": list(self.log),
            "recent": copy.deepcopy(self.recent),
            "result": copy.deepcopy(self.result),
        }

    def _restore(self, snap):
        self.board = snap["board"]
        self.turn = snap["turn"]
        self.shield = snap["shield"]
        self.rage_armed = snap["rage_armed"]
        self.rage_extra = snap["rage_extra"]
        self.guards = snap["guards"]
        self.guard_window = snap["guard_window"]
        self.guard_left = snap["guard_left"]
        self.deus = snap["deus"]
        self.moles = snap["moles"]
        self.stock = snap["stock"]
        self.active = snap["active"]
        self.mercenary_squares = snap["mercenary_squares"]
        self.walls = snap["walls"]
        self.freezes = snap["freezes"]
        self.clones = snap["clones"]
        self.ply = snap["ply"]
        self.log = snap["log"]
        self.recent = snap["recent"]
        self.result = snap["result"]

    def undo(self):
        if not self.stack:
            return False
        self._restore(self.stack.pop())
        return True

    # ------------------------------------------------------------------
    # Sıra sonu işlemleri
    # ------------------------------------------------------------------
    def _end_turn(self, mover, nxt):
        self.turn = nxt
        self.ply += 1

        # Duvarlar: her hamlede (iki taraftan biri) 1 azalır; 10 hamlede yıkılır.
        for wall in list(self.walls):
            wall["left"] -= 1
            if wall["left"] <= 0:
                self.walls.remove(wall)
                self._log(None, "walls", "Duvar yıkıldı (bakım masrafı): " + ", ".join(wall["squares"]), "🧱", "break")

        # Ayna klonları: sahibinin hamlelerinde yaşar; 3 hamle sonra kaybolur.
        for cl in list(self.clones[mover]):
            if cl.get("new"):
                cl["new"] = False
                continue
            cl["left"] -= 1
            if cl["left"] <= 0:
                self.clones[mover].remove(cl)
                self._log(mover, "mirror", "Ayna klonu kayboldu: " + cl["sq"], "🪞", "break")

        # Zemheri: sırası biten tarafın donmuş taşları 1 tur çözer.
        fz = self.freezes[mover]
        for sq in list(fz.keys()):
            fz[sq] -= 1
            if fz[sq] <= 0:
                del fz[sq]
                self._log(mover, "freeze", "Zemheri çözüldü: " + sq, "❄️", "break")

        # Kraliyet Korumaları penceresi: rakibin hamlesi sayılır.
        if self.guard_window[nxt] > 0:
            self.guard_window[nxt] -= 1

        if self.ply % ITEM_EVERY == 0:
            self._grant_round()

    def _after_move(self, color, move, captured_king):
        opp = other(color)
        finished = None
        if captured_king:
            finished = {
                "winner": color,
                "reason": "guard_king" if move[0] == "g" else "king_slain",
            }
        else:
            raw = self._raw_check(opp)
            if self.deus[color] > 0:
                # Deus Vult: tehdit değeri ne olursa olsun kalkanı kırar, şah çekince anında mat.
                if raw and self.shield[opp]:
                    self.shield[opp] = False
                    self._log(color, "deus", "Deus Vult kalkanı kırdı!", "✝️", "break")
                if raw and self.in_check(opp):
                    finished = {"winner": color, "reason": "deus_vult"}
                self.deus[color] -= 1
            if finished is None:
                self._break_shield(opp)
                self._break_shield(color)

        gave_check = self.in_check(opp)
        pass_turn = True
        if finished is None:
            if self.rage_extra[color] is not None:
                self.rage_extra[color] = None
                pass_turn = True
            elif self.rage_armed[color]:
                self.rage_armed[color] = False
                if not gave_check:
                    if move[0] == "m":
                        self.rage_extra[color] = chess.square_name(move[1].to_square)
                    else:
                        self.rage_extra[color] = move[2]
                    pass_turn = False

        if finished is None and pass_turn:
            self._end_turn(color, opp)
            finished = self._check_end()

        if finished:
            self.result = finished
            if finished.get("winner") == color:
                self.turn = color
        self.board.turn = _bc(self.turn)
        return finished

    def move(self, from_sq, to_sq, promo="q"):
        """Normal hamle. Döndürür: (ok, mesaj/notasyon)."""
        color = self.turn
        opp = other(color)
        if self.result:
            return False, "Oyun bitti."
        must = self._must_use(color)
        if must:
            names = ", ".join(ITEM_NAME[k] for k in must)
            return False, "Önce aktif öğeni kullanmalısın: " + names + "."
        self.board.turn = _bc(color)
        legal = self.legal_moves(color)
        chosen = None
        for mv in legal:
            if mv[0] == "m":
                m = mv[1]
                if chess.square_name(m.from_square) == from_sq and chess.square_name(m.to_square) == to_sq:
                    if m.promotion:
                        kind = PROMO.get(str(promo).lower() or "q", chess.QUEEN)
                        m = chess.Move(m.from_square, m.to_square, promotion=kind)
                    chosen = ("m", m)
                    break
            else:
                if mv[1] == from_sq and mv[2] == to_sq:
                    chosen = mv
                    break
        if chosen is None:
            if self.in_check(color):
                return False, "Bu hamle yasal değil (şahın tehdit altında)."
            return False, "Bu hamle yasal değil."

        notation = None
        if chosen[0] == "m":
            try:
                notation = self.board.san(chosen[1])
            except Exception:
                notation = from_sq + "-" + to_sq
        elif chosen[0] == "c":
            notation = "🪞 " + chosen[1] + "→" + chosen[2]
        else:
            notation = "Koruma " + chosen[1] + "→" + chosen[2]

        target_sq = chosen[1].to_square if chosen[0] == "m" else chess.parse_square(chosen[2])
        target_piece = self.board.piece_at(target_sq)
        captured_king = target_piece is not None and target_piece.piece_type == chess.KING

        self.last_meta = {}
        self.stack.append(self._snapshot())
        self._apply_raw(chosen, color)
        self.last_meta["captured_king"] = captured_king
        self._after_move(color, chosen, captured_king)
        return True, notation

    def _check_end(self):
        side = self.turn
        if self.board.king(_bc(side)) is None:
            return {"winner": other(side), "reason": "king_slain"}
        if self.board.king(_bc(other(side))) is None:
            return {"winner": side, "reason": "king_slain"}
        moves = self.legal_moves(side, ignore_must=True)
        if not moves:
            # Aktif ögeler (Öfke, Deus, Ayna, Zemheri) hamle değildir; sıra
            # onlarda olsa bile bu, mat/pat demek değildir. Işınlanma hamle
            # sayılır. Pasif ve yarı aktif ögeler de (Paralı Asker, Duvar,
            # Koruma, Köstebek) şahı kurtarabilir veya yeni bir hamle açabilir.
            if self._has_saving_action(side):
                return None
            if self.in_check(side):
                return {"winner": other(side), "reason": "checkmate"}
            return {"winner": None, "reason": "stalemate"}
        if not self.guards["w"] and not self.guards["b"] and not self.clones["w"] and not self.clones["b"] \
                and self.board.is_insufficient_material():
            return {"winner": None, "reason": "material"}
        if _fivefold(self.board):
            return {"winner": None, "reason": "fivefold"}
        if _seventyfive(self.board):
            return {"winner": None, "reason": "seventyfive"}
        return None

    # ------------------------------------------------------------------
    # Teleport
    # ------------------------------------------------------------------
    def _has_saving_action(self, color):
        """Hamlesi kalmayan taraf ögesiyle durumu kurtarabilir mi?

        Dönüşü olmayan hamlelerde (mat/pat) önce buna bakılır. Teleport bir
        hamledir. Paralı Asker, Duvar, Koruma ve Köstebek ise hamle değildir
        ama şahı tehditten kurtarabilir ya da yeni bir hamle açabilir.
        """
        if self._teleport_usable(color):
            return True
        opp = other(color)
        has_merc = self.stock[color].get("mercenary", 0) > 0
        has_walls = self.stock[color].get("walls", 0) > 0
        has_moles = self.moles[color] > 0
        has_guards = (self.in_check(color) and self.guard_window[color] > 0
                      and self.guard_left[color] > 0)
        if not (has_merc or has_walls or has_moles or has_guards):
            return False

        def saved():
            return (not self.in_check(color)) and bool(self.legal_moves(color, ignore_must=True))

        if has_guards:
            for sq in list(self.checking_squares(color)):
                snap = self._snapshot()
                ok, _msg = self.drop_guard(color, sq)
                gone = ok and saved()
                self._restore(snap)
                if gone:
                    return True

        if has_merc:
            for kind in MINOR_KEYS:
                for sq in chess.SQUARES:
                    snap = self._snapshot()
                    ok, _msg = self.place_mercenary(color, kind, chess.square_name(sq))
                    gone = ok and saved()
                    self._restore(snap)
                    if gone:
                        return True

        if has_moles:
            for sq in chess.SQUARES:
                name = chess.square_name(sq)
                if self.board.piece_at(sq) is None and name not in self.guards[opp]:
                    continue
                snap = self._snapshot()
                ok, _msg = self.mole(color, name)
                gone = ok and saved()
                self._restore(snap)
                if gone:
                    return True

        if has_walls:
            triples = []
            for r in range(8):
                for f in range(6):
                    triples.append([chess.square_name(chess.square(f + i, r)) for i in range(3)])
            for f in range(8):
                for r in range(6):
                    triples.append([chess.square_name(chess.square(f, r + i)) for i in range(3)])
            for tri in triples:
                snap = self._snapshot()
                ok, _msg = self.build_wall(color, tri)
                gone = ok and saved()
                self._restore(snap)
                if gone:
                    return True
        return False

    def _teleport_legal(self, color, from_sq, to_sq):
        try:
            fsq = chess.parse_square(from_sq)
            tsq = chess.parse_square(to_sq)
        except ValueError:
            return False
        piece = self.board.piece_at(fsq)
        if piece is None or piece.piece_type == chess.KING:
            return False
        if fsq == tsq:
            return False
        walls = self._wall_set()
        if to_sq in walls or self.clone_at(to_sq) is not None:
            return False
        if to_sq in self.guards["w"] or to_sq in self.guards["b"]:
            return False
        if self.board.piece_at(tsq) is not None:
            return False
        if piece.color != _bc(color):
            # Rakip taşı: korunuyorsa ışınlanmaz.
            if self.defended(from_sq, other(color)):
                return False
        bak = self._backup()
        self._apply_teleport(fsq, tsq, piece)
        ok = not self.in_check(color)
        self._revert(bak)
        return ok

    def _apply_teleport(self, fsq, tsq, piece):
        board = self.board
        board.remove_piece_at(fsq)
        moved = piece
        if piece.piece_type == chess.PAWN and chess.square_rank(tsq) in (0, 7):
            moved = chess.Piece(chess.QUEEN, piece.color)
        board.set_piece_at(tsq, moved)
        # Kale yerinden oynadıysa (veya ışınlandıysa) rok hakkı gider.
        for sq, right in ((chess.A1, chess.BB_A1), (chess.H1, chess.BB_H1),
                          (chess.A8, chess.BB_A8), (chess.H8, chess.BB_H8)):
            if fsq == sq:
                board.castling_rights &= ~right
        board.ep_square = None
        if self.mercenary_squares.get(chess.square_name(fsq)) is not None:
            col = self.mercenary_squares.pop(chess.square_name(fsq))
            self.mercenary_squares[chess.square_name(tsq)] = col

    def teleport(self, color, from_sq, to_sq):
        """Işınlanma: hamle sayılır, sırayı rakibe verir."""
        if self.turn != color:
            return False, "Sıra sende değil."
        if self.result:
            return False, "Oyun bitti."
        if self.active[color].get("teleport", 0) <= 0:
            return False, "Işınlanma hakkın yok."
        try:
            fsq = chess.parse_square(from_sq)
        except ValueError:
            return False, "Geçersiz kare."
        piece = self.board.piece_at(fsq)
        if piece is None:
            return False, "Bu karede ışınlanacak taş yok."
        if piece.piece_type == chess.KING:
            return False, "Şah ışınlanamaz."
        if piece.color != _bc(color) and self.defended(from_sq, other(color)):
            return False, "Rakip taşı korunuyor; ışınlanmaz."
        if not self._teleport_legal(color, from_sq, to_sq):
            return False, "Bu kareye ışınlanamaz (boş olmalı, kendi şahını tehdide sokmamalı)."

        opp = other(color)
        notation = "Işınlanma " + from_sq + "→" + to_sq
        self.last_meta = {}
        self.stack.append(self._snapshot())
        self.board.turn = _bc(color)
        self._apply_teleport(fsq, chess.parse_square(to_sq), piece)
        self.active[color]["teleport"] -= 1
        self.rage_extra[color] = None
        self._log(color, "teleport", "Işınlandı: " + from_sq + " → " + to_sq, "🌀", "action")
        self.last_meta["teleport"] = {"from": from_sq, "to": to_sq}
        self._after_move(color, ("t", from_sq, to_sq), False)
        return True, notation

    # ------------------------------------------------------------------
    # Aktif ögeler: Öfke, Deus, Ayna, Zemheri
    # ------------------------------------------------------------------
    def activate(self, color, item):
        if self.turn != color:
            return False, "Sıra sende değil."
        if self.result:
            return False, "Oyun bitti."
        if item not in ("rage", "deus"):
            return False, "Bu öğe böyle kullanılmaz."
        if self.active[color].get(item, 0) <= 0:
            return False, "Bu öğeden elinde yok."
        self.active[color][item] -= 1
        if item == "rage":
            self.rage_armed[color] = True
            msg = "Öfke İksiri içildi: bu hamlede taşın öfkeli (2 kez oynar)."
        else:
            self.deus[color] = 3
            msg = "Deus Vult çağrıldı: sonraki 3 hamlende şah çekersen anında mat; kalkanı da kırar."
        self._log(color, item, ITEM_NAME[item] + " kullanıldı", ITEM_ICON[item], "action")
        # Öge kullandıktan sonra hamle kalmadıysa (ve kurtaracak başka öge yoksa)
        # oyun burada biter; yoksa oyuncu hamlesiz kalıp kilitlenirdi.
        if not self.legal_moves(color, ignore_must=True) and not self._has_saving_action(color):
            if self.in_check(color):
                self.result = {"winner": other(color), "reason": "checkmate"}
            else:
                self.result = {"winner": None, "reason": "stalemate"}
        return True, msg

    def make_mirror(self, color, from_sq, to_sq):
        if self.turn != color:
            return False, "Sıra sende değil."
        if self.result:
            return False, "Oyun bitti."
        if self.active[color].get("mirror", 0) <= 0:
            return False, "Sihirli Ayna hakkın yok."
        try:
            fsq = chess.parse_square(from_sq)
            tsq = chess.parse_square(to_sq)
        except ValueError:
            return False, "Geçersiz kare."
        piece = self.board.piece_at(fsq)
        if piece is None or piece.color != _bc(color):
            return False, "Kendi taşını seçmelisin."
        if piece.piece_type == chess.KING:
            return False, "Şahın aynası olmaz."
        if max(abs(chess.square_file(fsq) - chess.square_file(tsq)),
               abs(chess.square_rank(fsq) - chess.square_rank(tsq))) != 1:
            return False, "Klon yanındaki boş bir kareye çıkar."
        if self.board.piece_at(tsq) is not None:
            return False, "O kare boş değil."
        if to_sq in self._wall_set() or self.clone_at(to_sq) is not None:
            return False, "O karede duvar veya klon var."
        if to_sq in self.guards["w"] or to_sq in self.guards["b"]:
            return False, "O karede bir Koruma var."
        kind = piece.symbol().lower()
        self.clones[color].append({"sq": to_sq, "kind": kind, "left": CLONE_LIFE, "new": True})
        self.active[color]["mirror"] -= 1
        self._log(color, "mirror", "Ayna klonu: " + to_sq + " (" + RUS_NAMES.get(kind, kind) + ")", ITEM_ICON["mirror"], "action")
        return True, "Ayna klonu " + to_sq + " karesinde belirdi. 3 hamlen boyunca yaşar."

    def cast_freeze(self, color, squares):
        if self.turn != color:
            return False, "Sıra sende değil."
        if self.result:
            return False, "Oyun bitti."
        if self.active[color].get("freeze", 0) <= 0:
            return False, "Zemheri Büyüsü hakkın yok."
        if not isinstance(squares, (list, tuple)) or len(squares) != 3:
            return False, "Tam 3 büyü seçmelisin (aynı taşa 3 kez de olur)."
        opp = other(color)
        counts = {}
        for name in squares:
            name = str(name)
            try:
                sq = chess.parse_square(name)
            except ValueError:
                return False, "Geçersiz kare: " + name
            if name in self.guards["w"] or name in self.guards["b"]:
                return False, "Koruma dondurulamaz."
            piece = self.board.piece_at(sq)
            is_clone = self.clone_at(name) is not None
            if is_clone:
                if self.clone_at(name) not in self.clones[opp]:
                    return False, "Bu klon rakip değil."
            elif piece is None or piece.color != _bc(opp):
                return False, "Sadece rakip taşları dondurulur."
            counts[name] = counts.get(name, 0) + 1
        for name, cnt in counts.items():
            cl = self.clone_at(name)
            if cl is not None:
                cl["left"] = 0
                self.clones[opp] = [c for c in self.clones[opp] if c is not cl]
                self._log(color, "freeze", "Ayna klonu buz oldu: " + name, "❄️", "break")
                continue
            self.freezes[opp][name] = self.freezes[opp].get(name, 0) + cnt
        self.active[color]["freeze"] -= 1
        msg = "Zemheri Büyüsü: " + ", ".join(n + "×" + str(counts[n]) for n in counts) + " donduruldu."
        self._log(color, "freeze", msg, ITEM_ICON["freeze"], "action")
        return True, msg

    # ------------------------------------------------------------------
    # Pasif ögeler: Paralı asker, Duvar
    # ------------------------------------------------------------------
    def place_mercenary(self, color, kind, sq_name):
        if self.turn != color:
            return False, "Sıra sende değil."
        if self.result:
            return False, "Oyun bitti."
        if self.stock[color].get("mercenary", 0) <= 0:
            return False, "Bekleyen paralı asker yok."
        if kind not in MINOR_KEYS:
            return False, "Paralı asker olarak kale, fil veya at seçilir (piyon kaldırıldı)."
        try:
            sq = chess.parse_square(sq_name)
        except ValueError:
            return False, "Geçersiz kare."
        if self.board.piece_at(sq) is not None:
            return False, "O karede bir taş var."
        if sq_name in self.guards["w"] or sq_name in self.guards["b"]:
            return False, "O karede bir Koruma var."
        if sq_name in self._wall_set() or self.clone_at(sq_name) is not None:
            return False, "O karede duvar veya klon var."
        piece = chess.Piece(PIECE_CHAR[kind], _bc(color))
        self.board.set_piece_at(sq, piece)
        enemy_king = self.board.king(_bc(other(color)))
        attacks_king = False
        if enemy_king is not None:
            hits = [chess.square_name(s) for s in self.board.attackers(_bc(color), enemy_king)]
            attacks_king = sq_name in hits
        if attacks_king:
            self.board.remove_piece_at(sq)
            return False, "Paralı asker koyulduğu anda şah tehdit edemez."
        self.board.ep_square = None
        self.mercenary_squares[sq_name] = color
        self.stock[color]["mercenary"] -= 1
        self._log(color, "mercenary", "Paralı asker yerleşti: " + sq_name + " (" + RUS_NAMES.get(kind, kind) + ")", "🪙", "action")
        return True, "Paralı asker " + sq_name + " karesine yerleşti."

    def build_wall(self, color, squares):
        if self.turn != color:
            return False, "Sıra sende değil."
        if self.result:
            return False, "Oyun bitti."
        if self.stock[color].get("walls", 0) <= 0:
            return False, "Duvar Ustaları hakkın yok."
        if not isinstance(squares, (list, tuple)) or len(squares) != 3:
            return False, "Duvar için 3 boş kare seçmelisin."
        walls = self._wall_set()
        names = []
        parsed = []
        for name in squares:
            name = str(name)
            try:
                sq = chess.parse_square(name)
            except ValueError:
                return False, "Geçersiz kare: " + name
            if name in walls:
                return False, "Orada zaten duvar var."
            if name in self.guards["w"] or name in self.guards["b"]:
                return False, "Korumanın olduğu kareye duvar örülmez."
            if self.board.piece_at(sq) is not None or self.clone_at(name) is not None:
                return False, "Duvar sadece boş karelere örülür."
            if name in names:
                return False, "Aynı kareye iki duvar olmaz."
            names.append(name)
            parsed.append((chess.square_file(sq), chess.square_rank(sq)))
        files = sorted(p[0] for p in parsed)
        ranks = sorted(p[1] for p in parsed)
        horizontal = len(set(ranks)) == 1 and files[1] - files[0] == 1 and files[2] - files[1] == 1
        vertical = len(set(files)) == 1 and ranks[1] - ranks[0] == 1 and ranks[2] - ranks[1] == 1
        if not (horizontal or vertical):
            return False, "Duvarlar düz bir çizgide yan yana 3 kare olmalı (yatay veya dikey)."
        self.walls.append({"squares": list(names), "left": WALL_LIFE})
        self.stock[color]["walls"] -= 1
        msg = "Duvar örüldü: " + ", ".join(names) + " (10 hamle sonra yıkılır)."
        self._log(color, "walls", msg, "🧱", "action")
        return True, msg

    # ------------------------------------------------------------------
    # Yarı aktif: Kraliyet Koruması, Köstebek
    # ------------------------------------------------------------------
    def drop_guard(self, color, sq_name):
        if self.turn != color:
            return False, "Sıra sende değil."
        if self.result:
            return False, "Oyun bitti."
        if not self.in_check(color):
            return False, "Şahın şu an tehdit altında değil."
        if self.guard_window[color] <= 0 or self.guard_left[color] <= 0:
            return False, "Kraliyet Korumaları hakkı yok."
        if sq_name not in self.checking_squares(color):
            return False, "Bu taş şahını tehdit etmiyor."
        sq = chess.parse_square(sq_name)
        piece = self.board.piece_at(sq)
        opp = other(color)
        if sq_name not in self.guards[opp] and (piece is None or piece.color != _bc(opp)):
            return False, "Bu karede rakip taş yok."
        if piece is not None and piece.piece_type == chess.KING:
            return False, "Koruma rakip şahın üstüne inemez."
        if sq_name in self._wall_set():
            return False, "Duvarın üstüne Koruma inemez."
        if sq_name in self.guards[opp]:
            self.guards[opp].remove(sq_name)
        if piece is not None:
            self.board.remove_piece_at(sq)
        if sq_name in self.mercenary_squares:
            self.mercenary_squares.pop(sq_name, None)
        self.guards[color].append(sq_name)
        self.guard_left[color] -= 1
        self._log(color, "guards", "Koruma indi: " + sq_name + " (kalan " + str(self.guard_left[color]) + ")", "🛡", "action")
        return True, "Koruma " + sq_name + " karesine indi."

    def mole(self, color, sq_name):
        if self.turn != color:
            return False, "Sıra sende değil."
        if self.result:
            return False, "Oyun bitti."
        if self.moles[color] <= 0:
            return False, "Köstebek hakkın yok."
        try:
            sq = chess.parse_square(sq_name)
        except ValueError:
            return False, "Geçersiz kare."
        opp = other(color)
        piece = self.board.piece_at(sq)
        is_enemy_piece = piece is not None and piece.color == _bc(opp)
        is_enemy_guard = sq_name in self.guards[opp]
        if not is_enemy_piece and not is_enemy_guard:
            return False, "Köstebek sadece rakip taşın altından çıkar."
        if piece is not None and piece.piece_type == chess.KING:
            return False, "Köstebek şahın altından çıkmaz."
        if sq_name in self._wall_set():
            return False, "Duvarın altından köstebek çıkmaz."
        tf, tr = chess.square_file(sq), chess.square_rank(sq)
        # Sana ait hiçbir taşa bitişik olmamalı: aralarında en az 1 kare boşluk kalmalı.
        for s in chess.SQUARES:
            p = self.board.piece_at(s)
            if p is None or p.color != _bc(color):
                continue
            if max(abs(chess.square_file(s) - tf), abs(chess.square_rank(s) - tr)) <= 1:
                return False, "Aralarında en az bir boş kare olmalı (taşlarına bitişik olamaz)."
        for gsq in self.guards[color]:
            g = chess.parse_square(gsq)
            if max(abs(chess.square_file(g) - tf), abs(chess.square_rank(g) - tr)) <= 1:
                return False, "Aralarında en az bir boş kare olmalı (taşlarına bitişik olamaz)."
        if is_enemy_guard:
            self.guards[opp].remove(sq_name)
        if piece is not None:
            self.board.remove_piece_at(sq)
        if sq_name in self.mercenary_squares:
            self.mercenary_squares.pop(sq_name, None)
        self.guards[color].append(sq_name)
        self.moles[color] -= 1
        self._log(color, "moles", "Köstebek çıktı: " + sq_name + " artık Koruma (kalan " + str(self.moles[color]) + ")", "🦫", "action")
        return True, "Köstebek " + sq_name + " altından çıktı; taş artık Koruma."

    # ------------------------------------------------------------------
    # Dışa aktarma
    # ------------------------------------------------------------------
    def public(self):
        cur = self.turn
        in_check = self.in_check(cur)
        probs = {}
        for c in ("w", "b"):
            w = self._weights(c)
            probs[c] = {k: round(v, 2) for k, v in w.items()}
        return {
            "turn": self.turn,
            "ply": self.ply,
            "next_item": ITEM_EVERY - (self.ply % ITEM_EVERY),
            "shield": dict(self.shield),
            "shield_limit": SHIELD_LIMIT,
            "rage_armed": dict(self.rage_armed),
            "rage_extra": dict(self.rage_extra),
            "guards": {"w": list(self.guards["w"]), "b": list(self.guards["b"])},
            "guard_window": dict(self.guard_window),
            "guard_left": dict(self.guard_left),
            "deus": dict(self.deus),
            "moles": dict(self.moles),
            "stock": copy.deepcopy(self.stock),
            "active": copy.deepcopy(self.active),
            "mercenary_squares": dict(self.mercenary_squares),
            "walls": copy.deepcopy(self.walls),
            "freezes": copy.deepcopy(self.freezes),
            "clones": copy.deepcopy(self.clones),
            "must_use": self._must_use(cur),
            "probs": probs,
            "log": self.log[-20:],
            "recent": self.recent,
            "in_check": in_check,
            "checking": self.checking_squares(cur) if in_check else [],
            "items": {
                k: {
                    "name": ITEM_NAME[k],
                    "icon": ITEM_ICON[k],
                    "category": ITEM_CATEGORY[k],
                    "base": dict(ITEM_TABLE).get(k, 0),
                }
                for k in ITEM_NAME
            },
        }