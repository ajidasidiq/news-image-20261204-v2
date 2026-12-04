"""Draw one image summing up the world news of Friday 4 December 2026.

Pure standard library. No network, no randomness, no clock: two runs
write byte-identical PNGs. Run:  python3 main.py
Writes entry.png into $MAKEFUN_OUTPUT_DIR, or /output when that is unset.
"""

import base64
import json
import math
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- palette
PAPER = (246, 241, 229)
INK = (25, 25, 25)
RED = (164, 31, 31)
NAVY = (31, 58, 95)
BLUE = (46, 92, 150)
GOLD = (201, 162, 39)
GREEN = (46, 110, 62)
GREY = (110, 105, 92)
LIGHT = (255, 255, 255)
SKY = (176, 214, 235)
STEEL = (90, 100, 110)

W, H = 1024, 1024


class Canvas:
    def __init__(self, w, h, bg):
        self.w = w
        self.h = h
        self.px = bytearray(bg * (w * h))

    def set(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i:i + 3] = bytes(c)

    def rect(self, x, y, w, h, c):
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.w, x + w), min(self.h, y + h)
        for yy in range(y0, y1):
            i = (yy * self.w + x0) * 3
            self.px[i:(yy * self.w + x1) * 3] = bytes(c) * (x1 - x0)

    def hline(self, x, y, w, c):
        self.rect(x, y, w, 1, c)

    def vline(self, x, y, h, c):
        self.rect(x, y, 1, h, c)

    def line(self, x0, y0, x1, y1, c, t=1):
        dx, dy = x1 - x0, y1 - y0
        n = max(abs(dx), abs(dy), 1)
        for i in range(n + 1):
            x = round(x0 + dx * i / n)
            y = round(y0 + dy * i / n)
            self.rect(x - t // 2, y - t // 2, t, t, c)

    def disc(self, cx, cy, r, c):
        for yy in range(cy - r, cy + r + 1):
            dx = int(math.sqrt(max(0, r * r - (yy - cy) ** 2)))
            self.rect(cx - dx, yy, dx * 2 + 1, 1, c)

    def ring(self, cx, cy, r, c, t=2):
        for a in range(360):
            rad = math.radians(a)
            for rr in range(r - t + 1, r + 1):
                self.set(round(cx + rr * math.cos(rad)),
                         round(cy + rr * math.sin(rad)), c)

    def poly(self, pts, c):
        # scanline fill, works for convex and concave polygons
        ys = [p[1] for p in pts]
        for y in range(max(0, min(ys)), min(self.h, max(ys) + 1)):
            xs = []
            n = len(pts)
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for j in range(0, len(xs) - 1, 2):
                self.rect(int(math.ceil(xs[j])), y,
                          int(math.floor(xs[j + 1])) - int(math.ceil(xs[j])) + 1,
                          1, c)

    def star(self, cx, cy, r_out, r_in, c, rot=-90):
        pts = []
        for i in range(10):
            r = r_out if i % 2 == 0 else r_in
            a = math.radians(rot + i * 36)
            pts.append((round(cx + r * math.cos(a)),
                        round(cy + r * math.sin(a))))
        self.poly(pts, c)

    def png(self):
        raw = b"".join(b"\x00" + bytes(self.px[y * self.w * 3:(y + 1) * self.w * 3])
                       for y in range(self.h))

        def chunk(kind, data):
            out = struct.pack(">I", len(data)) + kind + data
            return out + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)

        ihdr = struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# ------------------------------------------------------------------- font
with open(os.path.join(HERE, "font_data.json")) as f:
    FONT = json.load(f)


def _glyph_bits(g):
    raw = base64.b64decode(g["data"])
    bits = []
    for y in range(g["h"]):
        row = []
        for x in range(g["w"]):
            byte = raw[(y * g["w"] + x) // 8]
            bit = (byte >> (7 - (y * g["w"] + x) % 8)) & 1
            row.append(bit)
        bits.append(row)
    return bits


class Font:
    def __init__(self, name):
        self.glyphs = {}
        for ch, g in FONT["fonts"][name].items():
            self.glyphs[ch] = (g, _glyph_bits(g) if g["w"] else [])

    def width(self, text, scale):
        return sum(self.glyphs.get(ch, self.glyphs[" "])[0]["adv"] * scale
                   for ch in text)

    def draw(self, cv, x, y, text, scale, color, name=None):
        # (x, y) is the top-left of the text block; y is the baseline offset
        # handled per glyph via yoff so ascenders/descenders line up.
        cx = x
        for ch in text:
            g, bits = self.glyphs.get(ch, self.glyphs[" "])
            if g["w"]:
                gx = cx + g["xoff"] * scale
                gy = y + g["yoff"] * scale
                for sy in range(g["h"]):
                    for sx in range(g["w"]):
                        if bits[sy][sx]:
                            ox0 = int(gx + sx * scale)
                            oy0 = int(gy + sy * scale)
                            ox1 = int(gx + (sx + 1) * scale)
                            oy1 = int(gy + (sy + 1) * scale)
                            cv.rect(ox0, oy0, max(1, ox1 - ox0),
                                    max(1, oy1 - oy0), color)
            cx += g["adv"] * scale
        return cx

    def wrap(self, text, scale, max_w):
        lines, cur = [], ""
        for word in text.split(" "):
            trial = (cur + " " + word).strip()
            if self.width(trial, scale) <= max_w or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        return lines


REG = Font("regular")
BOLD = Font("bold")


def text(cv, x, y, s, scale, color, bold=False, align="left", font=None):
    f = font or (BOLD if bold else REG)
    w = f.width(s, scale)
    if align == "center":
        x -= w / 2
    elif align == "right":
        x -= w
    f.draw(cv, x, y, s, scale, color)
    return w


def para(cv, x, y, s, scale, color, max_w, leading, bold=False):
    f = BOLD if bold else REG
    for line in f.wrap(s, scale, max_w):
        f.draw(cv, x, y, line, scale, color)
        y += leading
    return y


# ------------------------------------------------------------- illustrations
def draw_train(cv, x, y, w, h):
    # ground + rails
    cv.rect(x, y + h - 26, w, 4, STEEL)
    cv.rect(x, y + h - 14, w, 4, STEEL)
    for tx in range(x + 8, x + w - 8, 26):
        cv.rect(tx, y + h - 26, 5, 16, (70, 60, 45))
    # smoke
    cv.disc(x + 62, y + 8, 12, (210, 205, 195))
    cv.disc(x + 84, y + 2, 9, (210, 205, 195))
    # locomotive body
    cv.rect(x + 30, y + 30, 190, 96, (34, 90, 48))
    cv.rect(x + 30, y + 30, 190, 10, (26, 68, 38))
    cv.rect(x + 30, y + 96, 190, 30, (20, 52, 30))
    # cabin + chimney
    cv.rect(x + 150, y + 8, 62, 30, (34, 90, 48))
    cv.rect(x + 196, y + 8, 14, 22, INK)
    # windows
    cv.rect(x + 48, y + 48, 34, 28, SKY)
    cv.rect(x + 96, y + 48, 34, 28, SKY)
    cv.rect(x + 158, y + 14, 44, 20, SKY)
    # stripe + wheels
    cv.rect(x + 30, y + 82, 190, 6, GOLD)
    for wx in (x + 62, x + 118, x + 174):
        cv.disc(wx, y + h - 34, 15, INK)
        cv.disc(wx, y + h - 34, 6, GREY)
    # carriage behind
    cv.rect(x + 230, y + 52, 110, 74, (140, 40, 36))
    cv.rect(x + 230, y + 52, 110, 8, (110, 30, 28))
    for wx in range(x + 242, x + 332, 26):
        cv.rect(wx, y + 64, 16, 22, SKY)
    cv.disc(x + 262, y + h - 34, 12, INK)
    cv.disc(x + 312, y + h - 34, 12, INK)


def draw_flag_china(cv, x, y, w, h):
    cv.rect(x, y, w, h, (222, 41, 16))
    cv.star(x + int(w * 0.22), y + int(h * 0.28), 9, 4, GOLD)
    for sx, sy in ((0.48, 0.12), (0.60, 0.26), (0.60, 0.46), (0.48, 0.60)):
        cv.star(x + int(w * sx), y + int(h * sy), 4, 2, GOLD)


def draw_flag_nk(cv, x, y, w, h):
    cv.rect(x, y, w, h, (255, 255, 255))
    cv.rect(x, y, w, int(h * 0.18), (16, 60, 150))
    cv.rect(x, y + h - int(h * 0.18), w, int(h * 0.18), (16, 60, 150))
    cv.rect(x, y + int(h * 0.18), w, h - 2 * int(h * 0.18), (222, 41, 16))
    cv.disc(x + int(w * 0.30), y + h // 2, 11, LIGHT)
    cv.star(x + int(w * 0.30), y + h // 2, 9, 4, (222, 41, 16))


def draw_flag_us(cv, x, y, w, h):
    for i in range(7):
        cv.rect(x, y + i * h // 7, w, h // 7 + 1,
                (178, 34, 52) if i % 2 == 0 else LIGHT)
    cv.rect(x, y, int(w * 0.42), int(h * 0.54), NAVY)
    for r in range(4):
        for c in range(5):
            cv.disc(x + 6 + c * 8, y + 5 + r * 7, 1, LIGHT)


def draw_fab(cv, x, y, w, h):
    cv.rect(x, y + 70, w, h - 70, (58, 68, 82))
    cv.rect(x, y + 70, w, 8, (40, 48, 60))
    for i in range(5):
        cv.rect(x + 12 + i * 34, y + 92, 22, 26, SKY)
    # sawtooth roof
    for i in range(4):
        cv.poly([(x + i * 44, y + 70), (x + i * 44 + 22, y + 46),
                 (x + i * 44 + 44, y + 70)], (40, 48, 60))
    # chip
    cx, cy = x + w - 78, y + 18
    cv.rect(cx - 26, cy - 4, 52, 52, INK)
    cv.rect(cx - 20, cy + 2, 40, 40, (30, 110, 80))
    cv.rect(cx - 8, cy + 14, 16, 16, GOLD)
    for px in range(-2, 3):
        cv.rect(cx - 26 + px * 11, cy - 12, 4, 8, GOLD)
        cv.rect(cx - 26 + px * 11, cy + 48, 4, 8, GOLD)


def draw_podium(cv, x, y, w, h):
    draw_flag_us(cv, x + 8, y + 6, 74, 44)
    cv.poly([(x + 110, y + 96), (x + 150, y + 96), (x + 142, y + 44),
             (x + 118, y + 44)], (70, 50, 38))
    cv.rect(x + 106, y + 40, 48, 8, (52, 38, 28))
    cv.disc(x + 130, y + 26, 13, (222, 190, 150))
    cv.rect(x + 118, y + 34, 24, 12, NAVY)
    cv.line(x + 142, y + 40, x + 156, y + 22, INK, 2)
    cv.disc(x + 157, y + 20, 4, INK)
    cv.rect(x + 118, y + 62, 24, 10, LIGHT)


def draw_chess(cv, x, y, sq):
    for r in range(8):
        for c in range(8):
            cv.rect(x + c * sq, y + r * sq, sq, sq,
                    LIGHT if (r + c) % 2 == 0 else INK)
    cv.rect(x - 3, y - 3, sq * 8 + 6, 3, GOLD)
    cv.rect(x - 3, y + sq * 8, sq * 8 + 6, 3, GOLD)
    cv.rect(x - 3, y - 3, 3, sq * 8 + 6, GOLD)
    cv.rect(x + sq * 8, y - 3, 3, sq * 8 + 6, GOLD)

    def piece(col, row, kind, color):
        px, py = x + col * sq + sq // 2, y + row * sq + sq // 2
        if color == LIGHT:
            cv.disc(px, py, 9, INK)
        if kind == "pawn":
            cv.disc(px, py - 3, 5, color)
            cv.rect(px - 6, py + 2, 12, 5, color)
        else:  # king
            cv.disc(px, py + 2, 7, color)
            cv.rect(px - 2, py - 12, 4, 8, color)
            cv.rect(px - 6, py - 10, 12, 4, color)

    piece(4, 0, "king", INK)
    piece(3, 1, "pawn", INK)
    piece(5, 1, "pawn", INK)
    piece(4, 7, "king", LIGHT)
    piece(3, 6, "pawn", LIGHT)
    piece(6, 6, "pawn", LIGHT)
    piece(2, 5, "pawn", LIGHT)


def draw_ball(cv, cx, cy, r):
    cv.disc(cx, cy, r, LIGHT)
    cv.ring(cx, cy, r, INK, 2)
    pts = []
    for i in range(5):
        a = math.radians(-90 + i * 72)
        pts.append((round(cx + r * 0.45 * math.cos(a)),
                    round(cy + r * 0.45 * math.sin(a))))
    cv.poly(pts, INK)
    for i in range(5):
        a = math.radians(-90 + i * 72)
        cv.line(round(cx + r * 0.45 * math.cos(a)),
                round(cy + r * 0.45 * math.sin(a)),
                round(cx + r * 0.95 * math.cos(a)),
                round(cy + r * 0.95 * math.sin(a)), INK, 2)


# ------------------------------------------------------------------- page
def panel(cv, x, y, w, h):
    cv.rect(x, y, w, h, LIGHT)
    cv.rect(x, y, w, 2, INK)
    cv.rect(x, y, 2, h, INK)
    cv.rect(x + w - 2, y, 2, h, INK)
    cv.rect(x, y + h - 2, w, 2, INK)


def kicker(cv, x, y, s, color=RED, scale=0.52):
    text(cv, x, y, s, scale, color, bold=True)


def build():
    cv = Canvas(W, H, PAPER)
    M = 28
    # top rules
    cv.rect(0, 0, W, 10, RED)
    cv.rect(0, H - 10, W, 10, RED)

    # masthead
    text(cv, W // 2, 80, "THE WORLD IN ONE DAY", 1.22, INK, bold=True,
         align="center")
    text(cv, W // 2, 152, "FRIDAY 4 DECEMBER 2026", 1.22, RED, bold=True,
         align="center")
    cv.rect(M, 168, W - 2 * M, 3, INK)
    cv.rect(M, 174, W - 2 * M, 1, INK)

    # ---- lead: Kim goes home
    ly, lh = 190, 268
    panel(cv, M, ly, W - 2 * M, lh)
    cv.rect(M, ly, W - 2 * M, 6, RED)
    kicker(cv, M + 22, ly + 30, "ASIA  •  DIPLOMACY")
    text(cv, M + 22, ly + 78, "KIM GOES HOME", 0.95, INK, bold=True)
    draw_train(cv, M + 22, ly + 118, 360, 128)
    draw_flag_china(cv, M + 392, ly + 132, 64, 42)
    draw_flag_nk(cv, M + 484, ly + 132, 64, 42)
    text(cv, M + 392, ly + 204, "CHINA", 0.5, GREY, bold=True)
    text(cv, M + 484, ly + 204, "N.KOREA", 0.5, GREY, bold=True)
    para(cv, M + 600, ly + 62,
         "Kim Jong Un crossed back into North Korea at dawn, ending his "
         "first state visit to China. Xi greeted him with a 21-gun salute "
         "in Beijing.",
         0.55, INK, 360, 30)

    # ---- middle row: two Trump panels
    my, mh, pw = 474, 276, 474
    # left: Arizona chips
    panel(cv, M, my, pw, mh)
    cv.rect(M, my, pw, 6, NAVY)
    draw_fab(cv, M + 22, my + 16, pw - 44, 108)
    kicker(cv, M + 22, my + 148, "UNITED STATES  •  CHIPS")
    text(cv, M + 22, my + 180, "TRUMP IN ARIZONA", 0.72, INK, bold=True)
    para(cv, M + 22, my + 212,
         "President Trump speaks at the groundbreaking of TSMC's new chip "
         "plant in Arizona.",
         0.55, INK, pw - 44, 28)
    # right: Reagan Forum
    rx = M + pw + 20
    panel(cv, rx, my, pw, mh)
    cv.rect(rx, my, pw, 6, NAVY)
    draw_podium(cv, rx + 22, my + 16, pw - 44, 108)
    kicker(cv, rx + 22, my + 148, "UNITED STATES  •  DEFENCE")
    text(cv, rx + 22, my + 180, "REAGAN FORUM", 0.72, INK, bold=True)
    para(cv, rx + 22, my + 212,
         "Later today, Trump speaks at the Reagan National Defense Forum "
         "in Simi Valley, California.",
         0.55, INK, pw - 44, 28)

    # ---- bottom row: chess + also today
    by, bh = 766, 222
    panel(cv, M, by, pw, bh)
    cv.rect(M, by, pw, 6, GREEN)
    draw_chess(cv, M + 24, by + 28, 18)
    kicker(cv, M + 196, by + 30, "SPORT  •  CHESS", scale=0.45)
    text(cv, M + 196, by + 62, "GAME 9", 0.68, INK, bold=True)
    text(cv, M + 196, by + 92, "IN GENEVA", 0.68, INK, bold=True)
    para(cv, M + 196, by + 122,
         "Sindarov leads Gukesh 5-3. Game 9 today, Sindarov as White.",
         0.5, INK, pw - 220, 26)
    # right: also today
    panel(cv, rx, by, pw, bh)
    cv.rect(rx, by, pw, 6, GOLD)
    draw_ball(cv, rx + 52, by + 62, 34)
    kicker(cv, rx + 104, by + 32, "ALSO TODAY")
    text(cv, rx + 104, by + 62, "PLAYERS TO FIFA", 0.68, INK, bold=True)
    para(cv, rx + 104, by + 100,
         "42 leading players, led by Gundogan and Flamini, write to FIFA "
         "asking for a players' council.",
         0.55, INK, pw - 128, 28)
    return cv


def main():
    outdir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(outdir, exist_ok=True)
    data = build().png()
    path = os.path.join(outdir, "entry.png")
    with open(path, "wb") as f:
        f.write(data)
    print("wrote", path, len(data), "bytes")


if __name__ == "__main__":
    main()
