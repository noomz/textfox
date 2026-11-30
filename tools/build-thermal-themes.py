#!/usr/bin/env python3
"""Rebuild the three unsigned, script-free Firefox themes shipped with Thermal Atlas (still contours)."""
import json
import math
from pathlib import Path
import struct
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import zlib

OUT = Path(__file__).resolve().parents[1] / 'prototypes/nova-thermal/themes'
PALETTES = {
    'Aurora': ('#7ddbed', '#b398fa', '#ff9568'),
    'Lichen': ('#77cac2', '#b4d68b', '#f9ac59'),
    'Cinder': ('#a2b3f5', '#e789a4', '#ffd38b'),
}


def rgb(color):
    return bytes.fromhex(color[1:])


def mix(base, tint, strength):
    return bytes(round(a + (b - a) * strength) for a, b in zip(base, tint))


def contours(stops):
    # Still isotherm rings like the preview's contour plate: 1px lines every 16px, tinted by the
    # cold → mid → hot spectrum. Firefox anchors header art to the top right, so the rings centre
    # there and stay in view behind the tab strip and the see-through toolbar.
    width, height = 2048, 192
    cx, cy, reach = width - 330, 64, 1050
    spacing, line, opacity = 16, 9.5, .65
    base, ramp = rgb('#131620'), list(stops)
    rows = bytearray()
    for y in range(height):
        rows.append(0)  # PNG scanline filter: none
        for x in range(width):
            r = math.hypot(x - cx, (y - cy) * 1.15)
            # Antialiased ring: full at the line centre, gone 1.25px either side.
            ring = max(0., 1 - max(0., abs(r % spacing - line) - .5) / .75)
            fade = min(1., max(0., (reach - r) / 260))
            t = min(1., max(0., (x - cx + .16 * (y - cy)) / (2 * reach) + .58))
            lo, hi, k = (ramp[0], ramp[1], t * 2) if t < .5 else (ramp[1], ramp[2], t * 2 - 1)
            rows.extend(mix(base, mix(lo, hi, k), ring * fade * opacity))

    return png(width, height, rows)


def png(width, height, rows):
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))

    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', zlib.compress(rows, 9)) + chunk(b'IEND', b'')


# The preview's still contour plate (index.html, article::after) as drawn at full size, 718 CSS px
# wide, scaled to the page width so the ring count and the edge stay put at any window size: the
# spectrum at 65% on #15161b behind 2px rings every 16 design px, centred at 88% 42%.
PLATE, PLATE_OPACITY, RING_CENTRE, DESIGN_WIDTH = '#15161b', .65, (.88, .42), 718
# The rotated box (rotate(-24deg)) turns the 105deg spectrum to 81deg; it spans the box's 695px
# gradient line, mid at the ring centre. The box's left edge, 280px from the ring centre, runs at 66deg.
SPECTRUM_ANGLE, SPECTRUM_HALF, CUT_ANGLE, CUT_DISTANCE = 81, 347, 66, 280
# The rings fade out across that edge instead of ending on it: plate from 14vw inside, clear 10vw past.
FADE_VW = (-14, 10)


def design_vw(px):
    return px * 100 / DESIGN_WIDTH


def at_ring_centre(degrees, offset_vw):
    # The ring centre's position on a viewport-sized linear-gradient line (the wallpaper is fixed), plus
    # offset_vw: 88% of the width along the angle's sine and 58% of the height (100% - 42%) along its cosine.
    a = math.radians(degrees)
    return RING_CENTRE[0] * 100 * math.sin(a) + offset_vw, (1 - RING_CENTRE[1]) * 100 * math.cos(a)


def plate_stops(palette):
    return ['#' + mix(rgb(PLATE), rgb(c), PLATE_OPACITY).hex() for c in palette]


def newtab_css(palette):
    def at(degrees, offset_vw):
        w, h = at_ring_centre(degrees, offset_vw)
        return f'calc({w:.2f}vw + {h:.2f}vh)'

    def vw(px):
        return f'{design_vw(px):.3f}vw'

    cut, half = -design_vw(CUT_DISTANCE), design_vw(SPECTRUM_HALF)
    cold, mid, hot = plate_stops(palette)
    wallpaper = (f'linear-gradient({CUT_ANGLE}deg, {PLATE} {at(CUT_ANGLE, cut + FADE_VW[0])}, transparent {at(CUT_ANGLE, cut + FADE_VW[1])}), '
                 f'repeating-radial-gradient(circle at {RING_CENTRE[0]:.0%} {RING_CENTRE[1]:.0%}, {PLATE} 0 {vw(8)}, transparent {vw(9)} {vw(10)}, {PLATE} {vw(11)} {vw(16)}), '
                 f'linear-gradient({SPECTRUM_ANGLE}deg, {cold} {at(SPECTRUM_ANGLE, -half)}, {mid} {at(SPECTRUM_ANGLE, 0)}, {hot} {at(SPECTRUM_ANGLE, half)})')
    # The plate is dark under any Firefox theme, so the page takes the preview's ink, and the logo sits
    # on the plate as the preview's headline does (article h2 span). A Customize wallpaper keeps its own.
    return f''':root {{
  --tf-newtab-wallpaper: {wallpaper};
}}
@-moz-document url("about:home"), url("about:newtab") {{
  :where(body:not([style*="--newtab-wallpaper:"])) {{
    color-scheme: dark !important;
    --newtab-contextual-text-primary-color: #efece5 !important;
    --newtab-text-primary-color: #efece5 !important;
    --newtab-background-color: {PLATE} !important;
    .logo-and-wordmark .wordmark::before {{
      width: fit-content;
      margin-inline: auto;
      padding: 0.5em 1ch;
      background-color: {PLATE};
    }}
  }}
}}
'''


def gradient_offset(x, y, width, height, degrees):
    # Distance of (x, y) along a CSS linear-gradient line from its start, in the same units as x and y.
    a = math.radians(degrees)
    dx, dy = math.sin(a), -math.cos(a)
    length = abs(width * dx) + abs(height * dy)
    return (x - width / 2) * dx + (y - height / 2) * dy + length / 2


def newtab_png(palette, width=1440, height=900, scale=2):
    # The same plate rasterised for a 1440x900 window at 2x; Firefox scales uploads to cover.
    plate, ramp = rgb(PLATE), list(map(rgb, plate_stops(palette)))
    vw, vh = width / 100, height / 100
    cx, cy = RING_CENTRE[0] * width, RING_CENTRE[1] * height
    px = lambda w_h: w_h[0] * vw + w_h[1] * vh
    cut = -design_vw(CUT_DISTANCE)
    fade_from, fade_to = (px(at_ring_centre(CUT_ANGLE, cut + f)) for f in FADE_VW)
    half = design_vw(SPECTRUM_HALF) * vw
    mid_at = px(at_ring_centre(SPECTRUM_ANGLE, 0))
    rows = bytearray()
    for row in range(height * scale):
        rows.append(0)
        y = (row + .5) / scale
        for column in range(width * scale):
            x = (column + .5) / scale
            m = math.hypot(x - cx, y - cy) * DESIGN_WIDTH / width % 16
            ring = 1. if 9 <= m <= 10 else (min(1., max(0., m - 8, 11 - m)) if 8 < m < 11 else 0.)
            fade = gradient_offset(x, y, width, height, CUT_ANGLE)
            ring *= min(1., max(0., (fade - fade_from) / (fade_to - fade_from)))
            k = (gradient_offset(x, y, width, height, SPECTRUM_ANGLE) - mid_at) / half
            lo, hi, k = (ramp[0], ramp[1], k + 1) if k < 0 else (ramp[1], ramp[2], k)
            rows.extend(mix(plate, mix(lo, hi, min(1., max(0., k))), ring))
    return png(width * scale, height * scale, rows)


def build(name, palette):
    cold, mid, hot = palette
    surface = '#' + mix(rgb('#101115'), rgb(cold), .13).hex()
    selected = '#' + mix(rgb('#101115'), rgb(mid), .22).hex()
    ink = '#efece5'
    # Let the contour art show behind the address-bar row, as the preview's 'Apply to browser UI too' does.
    see_through = 'rgba({}, {}, {}, .62)'.format(*bytes.fromhex(surface[1:]))
    slug = name.lower()
    manifest = {
        'manifest_version': 2, 'name': f'Thermal Atlas · {name}', 'version': '1.0.1',
        'description': f'Still {name} thermal contours for Firefox, designed for Textfox Nova.',
        'browser_specific_settings': {'gecko': {'id': f'thermal-atlas-{slug}@textfox.local'}},
        'theme': {'images': {'theme_frame': 'contours.png'}, 'colors': {
            'frame': '#131620', 'tab_background_text': ink, 'tab_selected': selected,
            'tab_text': ink, 'tab_line': mid, 'toolbar': see_through, 'toolbar_text': ink,
            'toolbar_field': '#15161b', 'toolbar_field_text': ink, 'toolbar_field_border_focus': mid,
            'icons': cold, 'icons_attention': hot, 'sidebar': surface, 'sidebar_text': ink,
            'sidebar_highlight': selected, 'sidebar_highlight_text': ink,
            'popup': surface, 'popup_text': ink, 'ntp_background': surface, 'ntp_text': ink,
        }},
    }
    with ZipFile(OUT / f'{slug}.xpi', 'w') as archive:
        for path, data in [('manifest.json', json.dumps(manifest, indent=2) + '\n'),
                           ('contours.png', contours(list(map(rgb, palette))))]:
            archive.writestr(ZipInfo(path), data, compress_type=ZIP_DEFLATED)
    # A Firefox theme cannot paint about:newtab, so each theme also ships the preview's contour plate
    # for it: a CSS snippet for textfox's --tf-newtab-wallpaper, and a PNG to upload in Customize.
    (OUT / f'{slug}-newtab.css').write_text(newtab_css(palette))
    (OUT / f'{slug}-wallpaper.png').write_bytes(newtab_png(palette))


if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    for name, stops in PALETTES.items():
        build(name, stops)
