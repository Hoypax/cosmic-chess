"""MEGA satranç: 16x16 tahta, iki kişi yüz yüze.

Taş dizilişi (her iki taraf için aynı sıra):
    a b c d e f g h i j k l m n o p
    K K A A V F F V Ş F F V A A K K
K=kale, A=at, V=vezir, F=fil, Ş=şah.
Her tarafın 4 kalesi, 4 atı, 4 fili, 3 veziri, 1 şahı ve 16 piyonu vardır (32 taş).
Tek sıra taş + tek sıra 16 piyonla başlar. Piyonlar açılışta 4 kareye kadar gidebilir.
Kale/piyon terfi dışında standart kurallar geçerlidir (rok ve geçerken alma yok).
"""

FILES = "abcdefghijklmnop"
SIZE = 16
BACK = "rrnnqbbqkbbqnnrr"

START_COUNTS = {"p": 16, "n": 4, "b": 4, "r": 4, "q": 3, "k": 1}
PIECE_VALUES = {"p": 1, "n": 3, "b": 3, "r": 5, "q": 9, "k": 0}

KNIGHT_OFFSETS = [(1, 2), (2, 1), (-1, 2), (-2, 1), (1, -2), (2, -1), (-1, -2), (-2, -1)]
KING_OFFSETS = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]
BISHOP_DIRS = [(1, 1), (1, -1), (-1, 1), (-1, -1)]
ROOK_DIRS = [(1, 0), (-1, 0), (0, 1), (0, -1)]


def square_name(f, r):
    return FILES[f] + str(r + 1)


def parse_square(name):
    name = name.strip().lower()
    if len(name) < 2 or name[0] not in FILES:
        raise ValueError("Geçersiz kare: " + name)
    f = FILES.index(name[0])
    r = int(name[1:]) - 1
    if not (0 <= r < SIZE):
        raise ValueError("Geçersiz kare: " + name)
    return f, r


def other(color):
    return "b" if color == "w" else "w"


class MegaBoard:
    def __init__(self):
        self.grid = [[None] * SIZE for _ in range(SIZE)]
        self.turn = "w"
        self.stack = []
        self.setup()

    def setup(self):
        self.grid = [[None] * SIZE for _ in range(SIZE)]
        for f, ch in enumerate(BACK):
            self.grid[0][f] = ("w", ch)
            self.grid[15][f] = ("b", ch)
            self.grid[1][f] = ("w", "p")
            self.grid[14][f] = ("b", "p")
        self.turn = "w"
        self.stack = []

    # ------------------------------------------------------------------
    # Taş erişimi
    # ------------------------------------------------------------------
    def at(self, f, r):
        if 0 <= f < SIZE and 0 <= r < SIZE:
            return self.grid[r][f]
        return None

    def find_king(self, color):
        for r in range(SIZE):
            for f in range(SIZE):
                p = self.grid[r][f]
                if p and p[0] == color and p[1] == "k":
                    return f, r
        return None

    def in_check(self, color):
        king = self.find_king(color)
        if king is None:
            return False
        return self.attacked(king[0], king[1], other(color))

    def attacked(self, f, r, by):
        """(f, r) karesi 'by' rengi tarafından tehdit ediliyor mu?"""
        # At
        for df, dr in KNIGHT_OFFSETS:
            p = self.at(f + df, r + dr)
            if p and p[0] == by and p[1] == "n":
                return True
        # Şah
        for df, dr in KING_OFFSETS:
            p = self.at(f + df, r + dr)
            if p and p[0] == by and p[1] == "k":
                return True
        # Piyon: beyaz yukarı (+r) ilerler, yani aşağıdaki kareleri tehdit eder
        pawn_dir = 1 if by == "w" else -1
        for df in (-1, 1):
            p = self.at(f + df, r - pawn_dir)
            if p and p[0] == by and p[1] == "p":
                return True
        # Kale / vezir (düz çizgiler)
        for df, dr in ROOK_DIRS:
            ff, rr = f + df, r + dr
            while 0 <= ff < SIZE and 0 <= rr < SIZE:
                p = self.grid[rr][ff]
                if p:
                    if p[0] == by and p[1] in ("r", "q"):
                        return True
                    break
                ff += df
                rr += dr
        # Fil / vezir (çaprazlar)
        for df, dr in BISHOP_DIRS:
            ff, rr = f + df, r + dr
            while 0 <= ff < SIZE and 0 <= rr < SIZE:
                p = self.grid[rr][ff]
                if p:
                    if p[0] == by and p[1] in ("b", "q"):
                        return True
                    break
                ff += df
                rr += dr
        return False

    # ------------------------------------------------------------------
    # Hamle üretimi
    # ------------------------------------------------------------------
    def pseudo_moves(self, color=None, only=None):
        color = color or self.turn
        moves = []

        def add_line(f, r, df, dr):
            ff, rr = f + df, r + dr
            while 0 <= ff < SIZE and 0 <= rr < SIZE:
                target = self.grid[rr][ff]
                if target is None:
                    moves.append((f, r, ff, rr, None))
                else:
                    if target[0] != color:
                        moves.append((f, r, ff, rr, None))
                    break
                ff += df
                rr += dr

        def add_step(f, r, df, dr, dirs):
            ff, rr = f + df, r + dr
            if 0 <= ff < SIZE and 0 <= rr < SIZE:
                target = self.grid[rr][ff]
                if target is None or target[0] != color:
                    moves.append((f, r, ff, rr, None))

        for r in range(SIZE):
            for f in range(SIZE):
                piece = self.grid[r][f]
                if piece is None or piece[0] != color:
                    continue
                if only is not None and (f, r) != only:
                    continue
                kind = piece[1]
                if kind == "p":
                    direction = 1 if color == "w" else -1
                    start_rank = r == 1 if color == "w" else r == 14
                    promo_rank = 15 if color == "w" else 0
                    nr = r + direction
                    if 0 <= nr < SIZE and self.grid[nr][f] is None:
                        promo = "q" if nr == promo_rank else None
                        moves.append((f, r, f, nr, promo))
                        if start_rank:
                            # MEGA piyonu açılışta 2, 3 veya 4 kare ileri gidebilir (yol boşsa).
                            for step in (2, 3, 4):
                                nrk = r + step * direction
                                if not (0 <= nrk < SIZE):
                                    break
                                if self.grid[nrk][f] is not None:
                                    break
                                moves.append((f, r, f, nrk, None))
                    for df in (-1, 1):
                        ff = f + df
                        if 0 <= ff < SIZE and 0 <= nr < SIZE:
                            target = self.grid[nr][ff]
                            if target is not None and target[0] != color:
                                promo = "q" if nr == promo_rank else None
                                moves.append((f, r, ff, nr, promo))
                elif kind == "n":
                    for df, dr in KNIGHT_OFFSETS:
                        add_step(f, r, df, dr, None)
                elif kind == "k":
                    for df, dr in KING_OFFSETS:
                        add_step(f, r, df, dr, None)
                elif kind == "b":
                    for df, dr in BISHOP_DIRS:
                        add_line(f, r, df, dr)
                elif kind == "r":
                    for df, dr in ROOK_DIRS:
                        add_line(f, r, df, dr)
                elif kind == "q":
                    for df, dr in BISHOP_DIRS:
                        add_line(f, r, df, dr)
                    for df, dr in ROOK_DIRS:
                        add_line(f, r, df, dr)
        return moves

    def push(self, move):
        f, r, tf, tr, promo = move
        piece = self.grid[r][f]
        captured = self.grid[tr][tf]
        if piece[1] == "p" and promo:
            moved = (piece[0], promo)
        else:
            moved = piece
        self.grid[r][f] = None
        self.grid[tr][tf] = moved
        self.stack.append((move, captured, piece))
        self.turn = other(self.turn)

    def pop(self):
        move, captured, piece = self.stack.pop()
        f, r, tf, tr, _promo = move
        self.grid[r][f] = piece
        self.grid[tr][tf] = captured
        self.turn = other(self.turn)

    def legal_moves(self, color=None, only=None):
        color = color or self.turn
        legal = []
        for move in self.pseudo_moves(color, only):
            self.push(move)
            ok = not self.in_check(color)
            self.pop()
            if ok:
                legal.append(move)
        return legal

    def is_checkmate(self):
        return self.in_check(self.turn) and not self.legal_moves()

    def is_stalemate(self):
        return not self.in_check(self.turn) and not self.legal_moves()

    # ------------------------------------------------------------------
    # Dışa aktarma
    # ------------------------------------------------------------------
    def squares(self):
        out = {}
        for r in range(SIZE):
            for f in range(SIZE):
                p = self.grid[r][f]
                if p:
                    out[square_name(f, r)] = {"t": p[1], "c": p[0]}
        return out

    def captured(self):
        counts = {"w": {}, "b": {}}
        for color in ("w", "b"):
            for kind in START_COUNTS:
                counts[color][kind] = 0
        for r in range(SIZE):
            for f in range(SIZE):
                p = self.grid[r][f]
                if p and p[1] in counts[p[0]]:
                    counts[p[0]][p[1]] += 1
        result = {"white": [], "black": []}
        symbols = {"q": "♛", "r": "♜", "b": "♝", "n": "♞", "p": "♟"}
        for kind in ("q", "r", "b", "n", "p"):
            for color in ("w", "b"):
                missing = START_COUNTS[kind] - counts[color][kind]
                owner = "white" if color == "w" else "black"
                catcher = "black" if owner == "white" else "white"
                result[catcher].extend([symbols[kind]] * max(0, missing))
        result["white"] = result["white"][:80]
        result["black"] = result["black"][:80]
        return result

    def material_score(self):
        """Beyaz açısından kaba materyal farkı (durum yazısı için)."""
        score = 0
        for r in range(SIZE):
            for f in range(SIZE):
                p = self.grid[r][f]
                if p:
                    score += PIECE_VALUES[p[1]] * (1 if p[0] == "w" else -1)
        return score
 