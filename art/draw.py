#!/usr/bin/python3
"""Draws the icon and all pictures as SVG. Only for developers: needs fontTools and Inter.

    art/draw.py /usr/share/fonts/opentype/inter/Inter-ExtraBold.otf && node art/render.js

The pictures that SplitSteam installs are in art/steam. The colours are those of the
screens on the join screen.
"""
import math
import random
import sys
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
BLUE, ORANGE, GREEN, PURPLE = "#4db5ff", "#ff9a52", "#5fd68a", "#e47bff"
DARK, PANEL, LIGHT = "#10151d", "#1b222d", "#f2f4f8"
font = TTFont(sys.argv[1])
glyphs, letters, advances = font.getGlyphSet(), font.getBestCmap(), font["hmtx"]


def gradient(name, top, bottom, x2=0, y2=1):
    return (f'<linearGradient id="{name}" x1="0" y1="0" x2="{x2}" y2="{y2}">'
            f'<stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/>'
            '</linearGradient>')


DEFS = (gradient("night", "#26303f", DARK) + gradient("blue", "#7cc9ff", "#2e93ea")
        + gradient("orange", "#ffb67e", "#f5762a"))


def words(text, x, y, size, fill=LIGHT, anchor="start", spacing=-0.02):
    """Text as shapes, so it looks the same everywhere."""
    scale, position, shapes = size / font["head"].unitsPerEm, 0, []
    for letter in text:
        pen = SVGPathPen(glyphs)
        glyphs[letters[ord(letter)]].draw(pen)
        shapes.append(f'<path transform="translate({position:.0f} 0)" d="{pen.getCommands()}"/>')
        position += advances[letters[ord(letter)]][0] + spacing * font["head"].unitsPerEm
    width = position * scale
    x -= {"start": 0, "middle": width / 2, "end": width}[anchor]
    return (f'<g fill="{fill}" transform="translate({x:.1f} {y}) scale({scale:.5f} -{scale:.5f})">'
            + "".join(shapes) + "</g>"), width


def mark():
    """One TV that is also a controller, shared by two players. 512 x 512, without background."""
    return ('<clipPath id="tv"><rect x="56" y="104" width="400" height="264" rx="44"/></clipPath>'
            '<g clip-path="url(#tv)"><path fill="url(#blue)" d="M0 92H290L212 380H0Z"/>'
            '<path fill="url(#orange)" d="M318 92H512V380H240Z"/></g>'
            '<rect x="168" y="396" width="176" height="26" rx="13" fill="#7a8496"/>'
            f'<g fill="{DARK}"><path d="M136 176h34v43h43v34h-43v43h-34v-43h-43v-34h43z"/>'
            '<circle cx="361" cy="192" r="21"/><circle cx="361" cy="280" r="21"/>'
            '<circle cx="317" cy="236" r="21"/><circle cx="405" cy="236" r="21"/></g>')


def svg(width, height, body, defs=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="{width}" height="{height}"><defs>{DEFS}{defs}</defs>{body}</svg>\n')


# --- What the four players play ----------------------------------------------
# Each is 1000 x 500, and drawn from simple shapes: no game's own art.

def ridge(seed, base, height, step, fill):
    rng = random.Random(seed)
    points = " ".join(f"{x},{base - rng.uniform(0.2, 1) * height:.0f}"
                      for x in range(-step, 1000 + 2 * step, step))
    return f'<polygon fill="{fill}" points="-200,520 {points} 1200,520"/>'


def mountains():
    return (f'<rect width="1000" height="500" fill="url(#sky1)"/><circle cx="330" cy="170" r="62" '
            'fill="#eaf6ff"/>' + ridge(3, 330, 170, 120, "#3f8fd6") + ridge(8, 420, 150, 90, "#255f9c")
            + ridge(5, 490, 90, 60, "#143a63"))


def race():
    lines = "".join(f'<path stroke="#ffd9b8" stroke-width="3" opacity=".5" d="M500 250L{x} 500"/>'
                    for x in range(-1500, 2600, 210))
    dashes = "".join(f'<polygon fill="#fff3e6" points="{500 - w},{y} {500 + w},{y} '
                     f'{500 + w * 1.4:.0f},{y + h} {500 - w * 1.4:.0f},{y + h}"/>'
                     for y, w, h in ((268, 2, 10), (296, 4, 20), (340, 8, 36), (412, 14, 64)))
    sun = "".join(f'<rect x="{500 - w}" y="{y}" width="{2 * w}" height="{h}" fill="#7d2a35"/>'
                  for y, h, w in ((176, 5, 119), (198, 8, 119), (222, 11, 115)))
    return ('<rect width="1000" height="500" fill="url(#sky2)"/><circle cx="500" cy="190" r="120" '
            f'fill="#ffe2a8"/>{sun}<rect y="250" width="1000" height="250" fill="#5a1f3a"/>{lines}'
            f'<polygon fill="#2b1426" points="485,250 515,250 860,500 140,500"/>{dashes}'
            '<path fill="#ff5d3b" d="M600 420l24-44h92l24 44v44H600z"/>'
            '<path fill="#2b1426" d="M630 384h80l12 30H618z"/>')


def platformer():
    blocks = "".join(f'<rect x="{x}" y="{y}" width="58" height="58" rx="8" fill="{c}"/>'
                     for x, y, c in ((300, 250, "#ffe27a"), (362, 250, "#2f9c62"),
                                     (424, 250, "#ffe27a"), (640, 170, "#2f9c62"),
                                     (702, 170, "#2f9c62"), (764, 170, "#ffe27a")))
    hills = "".join(f'<ellipse cx="{x}" cy="440" rx="{r}" ry="{r * .8:.0f}" fill="#46b877"/>'
                    for x, r in ((140, 160), (560, 210), (900, 170)))
    return (f'<rect width="1000" height="500" fill="url(#sky3)"/>{hills}'
            f'<rect y="410" width="1000" height="90" fill="#1f6d45"/>'
            f'<rect y="410" width="1000" height="18" fill="#a6f2c1"/>{blocks}'
            '<g fill="#16422c"><rect x="516" y="336" width="46" height="74" rx="18"/>'
            '<circle cx="539" cy="318" r="26"/></g>')


def space():
    rng = random.Random(4)
    stars = "".join(f'<circle cx="{rng.randrange(1000)}" cy="{rng.randrange(500)}" '
                    f'r="{rng.choice((2, 3, 4))}" fill="#fff" opacity="{rng.uniform(.3, 1):.1f}"/>'
                    for _ in range(80))
    return (f'<rect width="1000" height="500" fill="url(#sky4)"/>{stars}'
            '<circle cx="720" cy="170" r="96" fill="#f3b3ff"/>'
            '<ellipse cx="720" cy="170" rx="170" ry="26" fill="none" stroke="#fff" stroke-width="10" '
            'transform="rotate(-18 720 170)"/>'
            '<path fill="#fff" d="M400 300l46 110-46-24-46 24z"/>'
            '<path fill="#ffb14d" d="M388 398l12 52 12-52z"/>')


SKIES = (gradient("sky1", "#2c7fc9", "#bfe4ff") + gradient("sky2", "#7d2a5a", "#ff9a52")
         + gradient("sky3", "#8be8ae", "#d9ffe4") + gradient("sky4", "#2a1247", "#8b3fb0"))


def screen(x, y, width, height, name="s"):
    """A TV with four players, divided at a slant like the icon."""
    lean, gap, middle = height * .06, height * .012, y + height / 2
    left, right = x + width / 2 + lean, x + width / 2 - lean
    tiles = (
        (mountains, f"{x},{y} {left - gap},{y} {left - lean - gap},{middle - gap} {x},{middle - gap}"),
        (race, f"{left + gap},{y} {x + width},{y} {x + width},{middle - gap} "
               f"{left - lean + gap},{middle - gap}"),
        (platformer, f"{x},{middle + gap} {left - lean - gap},{middle + gap} {right - gap},"
                     f"{y + height} {x},{y + height}"),
        (space, f"{left - lean + gap},{middle + gap} {x + width},{middle + gap} "
                f"{x + width},{y + height} {right + gap},{y + height}"))
    result = (f'<rect x="{x - 14}" y="{y - 14}" width="{width + 28}" height="{height + 28}" rx="26" '
              'fill="#05070b"/>'
              f'<clipPath id="{name}"><rect x="{x}" y="{y}" width="{width}" height="{height}" rx="14"/>'
              f'</clipPath><g clip-path="url(#{name})">')
    for number, (draw, shape) in enumerate(tiles):
        half_w, half_h = width / 2 + lean, height / 2
        # Cover the tile without stretching.
        scale = max(half_w / 1000, half_h / 500)
        ox = (x if number % 2 == 0 else x + width / 2 - lean) - (1000 * scale - half_w) / 2
        oy = (y if number < 2 else middle) - (500 * scale - half_h) / 2
        result += (f'<clipPath id="{name}{number}"><polygon points="{shape}"/></clipPath>'
                   f'<g clip-path="url(#{name}{number})"><g transform="translate({ox:.1f} {oy:.1f}) '
                   f'scale({scale:.4f})">{draw()}</g></g>')
    return result + "</g>"


def friends(middle, floor, size, count=4):
    """People on a couch, seen from behind. size: the width of one place."""
    ink, colours = "#080b11", (BLUE, ORANGE, GREEN, PURPLE)
    width = size * count
    left, seat = middle - width / 2, floor - size * .52
    result = ""
    for number in range(count):
        x = left + size * (number + .5)
        rng = random.Random(number + 11)
        top = seat - size * (.52 + rng.uniform(-.05, .08))
        tilt = (-5, 4, -3, 6)[number % 4]
        head = size * .165
        colour = colours[number % 4]
        body = (f'<path d="M{-size * .34:.1f} {size * .75:.1f} C{-size * .36:.1f} {size * .3:.1f} '
                f'{-size * .2:.1f} {size * .22:.1f} 0 {size * .2:.1f} C{size * .2:.1f} {size * .22:.1f} '
                f'{size * .36:.1f} {size * .3:.1f} {size * .34:.1f} {size * .75:.1f}Z"/>'
                f'<rect x="{-head * .4:.1f}" y="0" width="{head * .8:.1f}" height="{size * .3:.1f}"/>')
        hair = (f'<ellipse rx="{head:.1f}" ry="{head * 1.14:.1f}"/>',
                f'<ellipse rx="{head:.1f}" ry="{head * 1.1:.1f}"/><circle cy="{-head * 1.35:.1f}" '
                f'r="{head * .42:.1f}"/>',
                f'<ellipse rx="{head * 1.02:.1f}" ry="{head * 1.1:.1f}"/><path d="M{-head * 1.1:.1f} 0 '
                f'V{head * 1.5:.1f} H{head * 1.1:.1f} V0Z"/>',
                f'<ellipse rx="{head:.1f}" ry="{head * 1.12:.1f}"/><path fill="none" stroke-width='
                f'"{head * .22:.1f}" stroke="{ink}" d="M{-head * 1.12:.1f} 0A{head * 1.12:.1f} '
                f'{head * 1.25:.1f} 0 0 1 {head * 1.12:.1f} 0"/><rect x="{-head * 1.35:.1f}" '
                f'y="{-head * .2:.1f}" width="{head * .45:.1f}" height="{head * .7:.1f}" rx="6"/><rect '
                f'x="{head * .9:.1f}" y="{-head * .2:.1f}" width="{head * .45:.1f}" '
                f'height="{head * .7:.1f}" rx="6"/>')[number % 4]
        shape = f'<g>{body}{hair}</g>'
        place = f'translate({x:.1f} {top:.1f}) rotate({tilt})'
        result += (f'<g transform="{place}"><g fill="{colour}" stroke="{colour}" stroke-width='
                   f'"{size * .035:.1f}" stroke-linejoin="round" opacity=".9">{shape}</g>'
                   f'<g fill="{ink}" transform="translate(0 {size * .018:.1f})">{shape}</g></g>')
    couch = (f'<rect x="{left - size * .3:.1f}" y="{seat:.1f}" width="{width + size * .6:.1f}" '
             f'height="{size}" rx="{size * .14:.1f}" fill="#0c1018"/>'
             f'<rect x="{left - size * .22:.1f}" y="{seat + 2:.1f}" width="{width + size * .44:.1f}" '
             f'height="{size * .022:.1f}" rx="4" fill="#3a4658"/>')
    for side in (left - size * .46, left + width + size * .1):
        couch += (f'<rect x="{side:.1f}" y="{seat - size * .1:.1f}" width="{size * .36:.1f}" '
                  f'height="{size * 1.2:.1f}" rx="{size * .16:.1f}" fill="#0a0e15"/>')
    return result + couch


def room(width, height, x, y, w, h, extra=""):
    """A dark room, lit by the TV in the players' colours."""
    glow = ""
    for number, (colour, cx, cy) in enumerate((
            (BLUE, x, y), (ORANGE, x + w, y), (GREEN, x, y + h), (PURPLE, x + w, y + h))):
        glow += (f'<radialGradient id="glow{number}" gradientUnits="userSpaceOnUse" cx="{cx}" '
                 f'cy="{cy}" r="{w * .75:.0f}"><stop offset="0" stop-color="{colour}" '
                 f'stop-opacity=".5"/><stop offset="1" stop-color="{colour}" stop-opacity="0"/>'
                 '</radialGradient>')
    body = f'<rect width="{width}" height="{height}" fill="#0b0f16"/>' + "".join(
        f'<rect width="{width}" height="{height}" fill="url(#glow{n})"/>' for n in range(4))
    return body + screen(x, y, w, h) + extra, glow + SKIES


def save(name, *picture):
    (HERE / name).write_text(svg(*picture))


def main():
    save("icon.svg", 512, 512, f'<rect width="512" height="512" rx="112" fill="url(#night)"/>{mark()}')

    title, width = words("SplitSteam", 0, 0, 190)
    total = 300 + width
    logo = (f'<g transform="translate(0 10) scale(.58)">{mark()}</g>'
            + words("SplitSteam", 318, 226, 190)[0])
    save("logo.svg", math.ceil(total + 50), 310, logo)

    # The background in Steam's library. Steam puts the logo on it at the bottom left.
    body, defs = room(3840, 1240, 1480, 90, 1640, 800)
    save("hero.svg", 3840, 1240, body + friends(2300, 1290, 430), defs)

    body, defs = room(600, 900, 36, 262, 528, 400)
    save("capsule.svg", 600, 900, body + friends(300, 922, 146)
         + f'<g transform="translate(236 24) scale(.25)">{mark()}</g>'
         + words("SplitSteam", 300, 208, 88, anchor="middle")[0], defs)

    body, defs = room(920, 430, 430, 50, 440, 250)
    save("header.svg", 920, 430, body + friends(650, 452, 118)
         + f'<g transform="translate(34 84) scale(.3)">{mark()}</g>'
         + words("SplitSteam", 40, 290, 68)[0], defs)

    def banner(width, height, tag):
        body, defs = room(width, height, width * .5, height * .11, width * .43, height * .56)
        big = width * .078
        left = width * .055
        return (width, height, body + friends(width * .715, height * 1.03, width * .098)
                + f'<g transform="translate({left - 8} {height * .06}) scale({height / 1700:.3f})">'
                f'{mark()}</g>' + words("SplitSteam", left, height * .6, big)[0]
                + words(tag, left, height * .6 + big * .72, big * .44, "#ffb67e", spacing=0)[0], defs)
    save("banner.svg", *banner(1600, 560, "Split screen anything."))
    save("social.svg", *banner(1280, 640, "Split screen anything."))


main()
