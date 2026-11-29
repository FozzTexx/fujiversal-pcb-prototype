#!/usr/bin/env python3
"""Generate the PCjr adapter: footprints, the PCjr connector symbol, the schematic and the
unrouted board.  tools/route.py routes the board afterwards.

Usage: python3 tools/gen.py
"""
import copy, json, os, re, subprocess, sys, tempfile, uuid
HERE = os.path.dirname(os.path.abspath(__file__))
PRJ = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from sexpr import parse, dump, find, findall, Q

NAME = LIB = 'PCjr-adapter'
PRETTY = os.path.join(PRJ, LIB + '.pretty')
SCH = os.path.join(PRJ, NAME + '.kicad_sch')
PCB = os.path.join(PRJ, NAME + '.kicad_pcb')
SYMLIB = os.path.join(PRJ, LIB + '.kicad_sym')
KICAD_SYMS = os.environ.get('KICAD_SYMBOL_DIR', '/usr/share/kicad/symbols')
NS = uuid.UUID('7d1e9a40-5c2b-4f8e-9a61-3c0b2d4e5f60')
ROOT = None


def uid(*k):
    return Q(str(uuid.uuid5(NS, '/'.join(map(str, k)))))


FONT = ['effects', ['font', ['size', 1.27, 1.27]]]

# --- the PCjr I/O channel (Tech Ref p.2-22; jr-IDE and BackBit PCjr sidecars agree) -------------
PCJR_A = ['D0', '+12V', 'D3', 'D5', 'D6', '+5V', 'A1', 'A3', 'A4', 'GND', 'A7', 'A9', 'A10', 'DRQ0', 'A13',
          'A14', 'A16', 'GND', 'A18', '~{IOR}', '~{IOW}', 'GND', 'HLDA', 'CLK', 'RESET', '+5V', '~{HRQ}',
          'IRQ1', 'IRQ2', 'Reserved']
PCJR_B = ['D1', 'D2', 'D4', 'GND', 'D7', 'A0', 'A2', 'GND', 'A5', 'A6', 'A8', '~{DACK0}', 'A11', 'A12', 'GND',
          'A15', 'GND', 'A17', 'A19', 'GND', '~{MEMR}', '~{MEMW}', 'ALE', 'GND', 'IO/~{M}', 'READY',
          '~{CARD_SLCTD}', 'GND', 'IRQ7', 'AUDIO_IN']
PITCH = 2.54

# --- parts --------------------------------------------------------------------------------------


class Part:
    def __init__(self, ref, lib_id, value, fp, desc, mpn='', mfr='', lcsc='', pins=None, bom=True):
        self.ref, self.lib_id, self.value, self.fp, self.desc = ref, lib_id, value, LIB + ':' + fp, desc
        self.mpn, self.mfr, self.lcsc, self.pins, self.bom = mpn, mfr, lcsc, pins or {}, bom


def pcjr_pins():
    """J1 pin -> net. Only the signals the card uses; the pass-through carries all 60 anyway."""
    sig = {'~{IOR}': '~{IOR}', '~{IOW}': '~{IOW}', '~{MEMR}': '~{MEMR}', '~{MEMW}': '~{MEMW}', 'ALE': 'ALE',
           'RESET': 'RESET', 'READY': 'READY', '~{CARD_SLCTD}': '~{CARD_SLCTD}', 'IRQ2': 'IRQ2', 'IRQ7': 'IRQ7',
           'GND': 'GND', '+5V': 'PCJR_5V'}
    out = {}
    for row, names in (('A', PCJR_A), ('B', PCJR_B)):
        for n, nm in enumerate(names, 1):
            if re.fullmatch(r'[AD]\d+', nm):
                out[row + str(n)] = nm
            elif nm in sig:
                out[row + str(n)] = sig[nm]
    return out


# ISA edge: KiCad Connector:Bus_ISA_8bit numbers B1-B31 as 1-31 and A1-A31 as 32-62.
def isa(side, n):
    return str(n if side == 'B' else 31 + n)


def isa_pins():
    p = {}
    for b in range(8):
        p[isa('A', 9 - b)] = 'D%d' % b              # SD0-SD7 = A9..A2
    for a in range(20):
        p[isa('A', 31 - a)] = 'A%d' % a             # SA0-SA19 = A31..A12
    p.update({isa('B', 12): '~{MEMR}', isa('B', 11): '~{MEMW}', isa('B', 14): '~{IOR}', isa('B', 13): '~{IOW}',
              isa('B', 28): 'ALE', isa('B', 2): 'RESET', isa('A', 10): 'READY', isa('A', 11): '~{CARD_SLCTD}',
              isa('B', 4): 'IRQ2', isa('B', 21): 'IRQ7', isa('B', 20): 'ISA_CLK',
              isa('B', 3): '+5V', isa('B', 29): '+5V',
              isa('B', 1): 'GND', isa('B', 10): 'GND', isa('B', 31): 'GND'})
    return p


R0603, C0603, LED0603 = 'R_0603_1608Metric', 'C_0603_1608Metric', 'LED_0603_1608Metric'
PARTS = [
    Part('J1', LIB + ':PCjr_IO_Channel', 'PCjr I/O channel', 'PCjr_IO_Channel_2x30_P2.54mm_PassThrough',
         'PCjr side connector, pressed through: receptacle on B (to the PCjr), pin shroud on F (next sidecar)',
         '532771-2 + 532773-2', 'TE Connectivity (AMP)', pins=pcjr_pins()),
    Part('J2', 'Connector:Bus_ISA_8bit', 'Bus_ISA_8bit', 'ISA_8bit_Female',
         '8-bit ISA card socket, straddle mount on the tab (as the MSX and CoCo adapters)', pins=isa_pins()),
    Part('J3', 'Connector:USB_C_Receptacle_USB2.0_16P', 'USB-C', 'USB_C_Receptacle_HRO_TYPE-C-31-M-12',
         'USB-C power in (5 V only, no data)', 'TYPE-C-31-M-12', 'Korean Hroparts Elec', 'C165948',
         pins={**{p: 'VBUS' for p in ('A4', 'A9', 'B4', 'B9')}, **{p: 'GND' for p in ('A1', 'A12', 'B1', 'B12', 'SH')},
               'A5': 'CC1', 'B5': 'CC2'}),
    Part('F1', 'Device:Polyfuse', '1.1A', 'Fuse_1206_3216Metric', 'VBUS resettable fuse, 1.1 A hold / 2.2 A trip',
         'SMD1206B110TFT', 'Brightking', 'C269119', pins={'1': 'VBUS', '2': 'VBUS_F'}),
    Part('R1', 'Device:R', '5.1k', R0603, 'CC1 Rd: 5 V from a USB-C source', '0603WAF5101T5E', 'UNI-ROYAL', 'C23186',
         pins={'1': 'CC1', '2': 'GND'}),
    Part('R2', 'Device:R', '5.1k', R0603, 'CC2 Rd: 5 V from a USB-C source', '0603WAF5101T5E', 'UNI-ROYAL', 'C23186',
         pins={'1': 'CC2', '2': 'GND'}),
    Part('U1', 'Power_Management:TPS2116DRL', 'TPS2116DRL', 'SOT-583-8',
         'power mux, priority mode: USB-C (VIN1) first, the PCjr +5V (VIN2) otherwise', 'TPS2116DRLR',
         'Texas Instruments', 'C3235557',
         pins={'1': 'GND', '2': '+5V', '7': '+5V', '3': 'VBUS_F', '5': 'VBUS_F', '4': 'PR1', '6': 'PCJR_5V'}),
    Part('R3', 'Device:R', '33k', R0603, 'PR1 divider top: USB-C selected above ~4.3 V', '0603WAF3302T5E',
         'UNI-ROYAL', 'C4216', pins={'1': 'VBUS_F', '2': 'PR1'}),
    Part('R4', 'Device:R', '10k', R0603, 'PR1 divider bottom', '0603WAF1002T5E', 'UNI-ROYAL', 'C25804',
         pins={'1': 'PR1', '2': 'GND'}),
    Part('C1', 'Device:C', '10uF', C0603, 'VIN1 (USB-C) input', 'CL10A106KP8NNNC', 'Samsung Electro-Mechanics',
         'C19702', pins={'1': 'VBUS_F', '2': 'GND'}),
    Part('C2', 'Device:C', '10uF', C0603, 'VIN2 (PCjr +5V) input', 'CL10A106KP8NNNC', 'Samsung Electro-Mechanics',
         'C19702', pins={'1': 'PCJR_5V', '2': 'GND'}),
    Part('C3', 'Device:C', '10uF', C0603, '+5V to the card', 'CL10A106KP8NNNC', 'Samsung Electro-Mechanics',
         'C19702', pins={'1': '+5V', '2': 'GND'}),
    Part('C4', 'Device:C', '100nF', C0603, '+5V to the card', 'CC0603KRX7R9BB104', 'YAGEO', 'C14663',
         pins={'1': '+5V', '2': 'GND'}),
    Part('R5', 'Device:R', '1k', R0603, 'ISA CLK held low: the card reads a stopped clock as a PCjr',
         '0603WAF1001T5E', 'UNI-ROYAL', 'C21190', pins={'1': 'ISA_CLK', '2': 'GND'}),
    Part('R6', 'Device:R', '680R', R0603, 'power LED series (~2 mA)', '0603WAF6800T5E', 'UNI-ROYAL', 'C23228',
         pins={'1': '+5V', '2': 'LED_A'}),
    Part('D1', 'Device:LED', 'red', LED0603, '+5V to the card', 'KT-0603R', 'Hubei KENTO Elec', 'C2286',
         pins={'1': 'GND', '2': 'LED_A'}),
    Part('H1', 'Mechanical:MountingHole_Pad', 'M3', 'MountingHole_3.2mm_M3_Pad_Via', 'M3 mounting hole, GND',
         pins={'1': 'GND'}, bom=False),
    Part('H2', 'Mechanical:MountingHole_Pad', 'M3', 'MountingHole_3.2mm_M3_Pad_Via', 'M3 mounting hole, GND',
         pins={'1': 'GND'}, bom=False),
]
STOCK = {'Connector': ['Bus_ISA_8bit', 'USB_C_Receptacle_USB2.0_16P'], 'Power_Management': ['TPS2116DRL'],
         'Device': ['R', 'C', 'LED', 'Polyfuse'], 'Mechanical': ['MountingHole_Pad'],
         'power': ['GND', '+5V', 'PWR_FLAG']}
POWER = {'GND', '+5V'}                 # drawn as power symbols; every other net is a label
FLAGS = {('C1', '1'): 'VBUS_F', ('C2', '1'): 'PCJR_5V', ('C3', '2'): 'GND'}   # nets ERC wants a PWR_FLAG on
TWO_PIN = ('Device:R', 'Device:C', 'Device:Polyfuse', 'Device:LED')             # fields beside the body

# --- footprints ---------------------------------------------------------------------------------


def fp_line(x1, y1, x2, y2, layer, w):
    return ['fp_line', ['start', x1, y1], ['end', x2, y2], ['stroke', ['width', w], ['type', 'solid']],
            ['layer', Q(layer)], ['uuid', uid('fpl', x1, y1, x2, y2, layer)]]


def fp_rect(x1, y1, x2, y2, layer, w):
    return [fp_line(x1, y1, x2, y1, layer, w), fp_line(x2, y1, x2, y2, layer, w),
            fp_line(x2, y2, x1, y2, layer, w), fp_line(x1, y2, x1, y1, layer, w)]


def make_pcjr_fp():
    """Origin at A1. Viewed from F (the pin-shroud side): A row above B, pin 1 at the left, as on the
    jr-IDE (B row 8.89 mm and A row 11.43 mm from the bottom edge). AMP body 96.52 x 10.16 mm with a
    3.2 mm post 8.636 mm beyond each end pin, on both faces."""
    n = 30
    last = (n - 1) * PITCH
    body = (-11.43, -3.81, last + 11.43, PITCH + 3.81)
    fp = ['footprint', Q('PCjr_IO_Channel_2x30_P2.54mm_PassThrough'), ['version', 20260206],
          ['generator', Q('pcbnew')], ['generator_version', Q('10.0')], ['layer', Q('F.Cu')],
          ['descr', Q('IBM PCjr I/O channel (side) connector, AMP 532771-2 receptacle + 532773-2 pin shroud '
                      'pressed through the board; rows A (pins A1-A30) and B, 2.54 mm')],
          ['tags', Q('PCjr sidecar I/O channel')],
          ['property', Q('Reference'), Q('REF**'), ['at', last / 2, body[1] - 1.5, 0], ['layer', Q('F.SilkS')],
           ['uuid', uid('pcjrfp', 'ref')], ['effects', ['font', ['size', 1, 1], ['thickness', 0.15]]]],
          ['property', Q('Value'), Q('PCjr_IO_Channel'), ['at', last / 2, body[3] + 1.5, 0], ['layer', Q('F.Fab')],
           ['uuid', uid('pcjrfp', 'val')], ['effects', ['font', ['size', 1, 1], ['thickness', 0.15]]]],
          ['attr', 'through_hole']]
    fp += fp_rect(*body, 'F.SilkS', 0.12)
    fp += fp_rect(*body, 'F.Fab', 0.1)
    fp += fp_rect(*body, 'B.Fab', 0.1)
    c = (body[0] - 0.25, body[1] - 0.25, body[2] + 0.25, body[3] + 0.25)
    fp += fp_rect(*c, 'F.CrtYd', 0.05)
    fp += fp_rect(*c, 'B.CrtYd', 0.05)
    fp.append(['fp_text', 'user', Q('A1'), ['at', -2.2, 0, 0], ['layer', Q('F.SilkS')], ['uuid', uid('pcjrfp', 'a1')],
               ['effects', ['font', ['size', 0.8, 0.8], ['thickness', 0.12]]]])
    fp.append(['fp_text', 'user', Q('B1'), ['at', -2.2, PITCH, 0], ['layer', Q('F.SilkS')], ['uuid', uid('pcjrfp', 'b1')],
               ['effects', ['font', ['size', 0.8, 0.8], ['thickness', 0.12]]]])
    for row, y in (('A', 0.0), ('B', PITCH)):
        for i in range(n):
            shape = 'rect' if (row, i) == ('A', 0) else 'circle'
            fp.append(['pad', Q('%s%d' % (row, i + 1)), 'thru_hole', shape, ['at', i * PITCH, y], ['size', 1.8, 1.8],
                       ['drill', 1.143], ['layers', Q('*.Cu'), Q('*.Mask')], ['remove_unused_layers', 'no'],
                       ['uuid', uid('pcjrfp', row, i)]])
    for x in (-8.636, last + 8.636):
        fp.append(['pad', Q(''), 'np_thru_hole', 'circle', ['at', x, PITCH / 2], ['size', 3.2, 3.2], ['drill', 3.2],
                   ['layers', Q('*.Cu'), Q('*.Mask')], ['uuid', uid('pcjrfp', 'post', x)]])
    fp.append(['embedded_fonts', 'no'])
    open(os.path.join(PRETTY, 'PCjr_IO_Channel_2x30_P2.54mm_PassThrough.kicad_mod'), 'w').write(dump(fp) + '\n')


def sexpr_at(s, i):
    depth = 0
    for j in range(i, len(s)):
        if s[j] == '(':
            depth += 1
        elif s[j] == ')':
            depth -= 1
            if depth == 0:
                return s[i:j + 1]
    raise ValueError('unbalanced')


def rot_xy(x, y, ang):
    """Footprint-local -> offset in board coordinates for a footprint at rotation ang (KiCad: CCW on screen)."""
    import math
    a = math.radians(ang)
    return (round(x * math.cos(a) + y * math.sin(a), 6), round(-x * math.sin(a) + y * math.cos(a), 6))


def zone_points(z, fn):
    for e in z:
        if isinstance(e, list) and e and e[0] == 'polygon':
            for pt in find(e, 'pts')[1:]:
                pt[1], pt[2] = fn(float(pt[1]), float(pt[2]))


def make_isa_fp():
    """Fozz's ISA_8bit_Female, as embedded in MSX-adapter.kicad_pcb (the 'parts' library is not in the repo)."""
    src = os.path.join(os.path.dirname(PRJ), 'MSX-adapter', 'MSX-adapter.kicad_pcb')
    s = open(src).read()
    fp = parse(sexpr_at(s, s.index('(footprint "parts:ISA_8bit_Female"')))
    at = find(fp, 'at')
    ox, oy, orot = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0
    out = ['footprint', Q('ISA_8bit_Female'), ['version', 20260206], ['generator', Q('pcbnew')],
           ['generator_version', Q('10.0')]]
    for e in fp[2:]:
        if not isinstance(e, list):
            continue
        if e[0] in ('at', 'uuid', 'path', 'sheetname', 'sheetfile'):
            continue
        e = copy.deepcopy(e)
        if e[0] == 'property':
            at = find(e, 'at')
            if at and len(at) > 3:
                at[3] = (float(at[3]) - 180) % 360      # the MSX copy sat at 180; store it unrotated
            if e[1] == 'Reference':
                e[2] = Q('REF**')
        if e[0] in ('pad', 'fp_text', 'fp_line', 'fp_arc', 'fp_rect', 'fp_poly', 'zone'):
            for k in range(len(e) - 1, -1, -1):
                x = e[k]
                if isinstance(x, list) and x and x[0] in ('net', 'pinfunction', 'pintype', 'net_name'):
                    del e[k]
            if e[0] in ('pad', 'fp_text'):
                at = find(e, 'at')
                if at and len(at) > 3:
                    ang = (float(at[3]) - 180) % 360
                    at[:] = at[:3] + ([ang] if ang else [])
            if e[0] == 'zone':                    # board copy is absolute; the library wants it local
                e = [x for x in e if not (isinstance(x, list) and x and x[0] in ('net', 'filled_polygon'))]
                zone_points(e, lambda x, y: rot_xy(x - ox, y - oy, -orot))
        out.append(e)
    out.append(['embedded_fonts', 'no'])
    open(os.path.join(PRETTY, 'ISA_8bit_Female.kicad_mod'), 'w').write(dump(out) + '\n')


def load_fp(name):
    return parse(open(os.path.join(PRETTY, name + '.kicad_mod')).read())

# --- symbols ------------------------------------------------------------------------------------


def flatten(lib, name, syms):
    s = syms[name]
    ext = find(s, 'extends')
    if not ext:
        out = copy.deepcopy(s)
    else:
        out = flatten(lib, str(ext[1]), syms)
        parent = out[1].split(':', 1)[1]
        mine = {str(p[1]): p for p in findall(s, 'property')}
        for i, e in enumerate(out):
            if isinstance(e, list) and e and e[0] == 'property' and str(e[1]) in mine:
                out[i] = copy.deepcopy(mine.pop(str(e[1])))
        for sub in findall(out, 'symbol'):
            sub[1] = Q(name + str(sub[1])[len(parent):])
    out[1] = Q(lib + ':' + name)
    return out


def pcjr_symbol():
    rows = len(PCJR_A)
    top = (rows - 1) * PITCH / 2
    body = ['symbol', Q('PCjr_IO_Channel_0_1'),
            ['rectangle', ['start', -12.7, top + PITCH], ['end', 12.7, -top - PITCH],
             ['stroke', ['width', 0.254], ['type', 'default']], ['fill', ['type', 'background']]]]
    pins = ['symbol', Q('PCjr_IO_Channel_1_1')]
    for row, names, x, ang in (('A', PCJR_A, -15.24, 0), ('B', PCJR_B, 15.24, 180)):
        for n, nm in enumerate(names, 1):
            kind = 'passive'
            pins.append(['pin', kind, 'line', ['at', x, top - (n - 1) * PITCH, ang], ['length', 2.54],
                         ['name', Q(nm), FONT], ['number', Q('%s%d' % (row, n)), FONT]])
    sym = ['symbol', Q('PCjr_IO_Channel'), ['pin_names', ['offset', 1.016]], ['exclude_from_sim', 'no'],
           ['in_bom', 'yes'], ['on_board', 'yes'],
           ['property', Q('Reference'), Q('J'), ['at', 0, top + 5.08, 0], FONT],
           ['property', Q('Value'), Q('PCjr_IO_Channel'), ['at', 0, -top - 5.08, 0], FONT],
           ['property', Q('Footprint'), Q(LIB + ':PCjr_IO_Channel_2x30_P2.54mm_PassThrough'), ['at', 0, 0, 0],
            ['effects', ['font', ['size', 1.27, 1.27]], ['hide', 'yes']]],
           ['property', Q('Datasheet'), Q(''), ['at', 0, 0, 0], ['effects', ['font', ['size', 1.27, 1.27]], ['hide', 'yes']]],
           ['property', Q('Description'), Q('IBM PCjr I/O channel (side connector), IBM PCjr Technical Reference '
                                             'p.2-22'), ['at', 0, 0, 0],
            ['effects', ['font', ['size', 1.27, 1.27]], ['hide', 'yes']]],
           body, pins, ['embedded_fonts', 'no']]
    lib = ['kicad_symbol_lib', ['version', 20241209], ['generator', Q('kicad_symbol_editor')],
           ['generator_version', Q('9.0')], sym]
    open(SYMLIB, 'w').write(dump(lib) + '\n')
    out = copy.deepcopy(sym)
    out[1] = Q(LIB + ':PCjr_IO_Channel')
    return out


def lib_symbols():
    got = {}
    for lib, names in STOCK.items():
        t = parse(open(os.path.join(KICAD_SYMS, lib + '.kicad_sym')).read())
        syms = {str(s[1]): s for s in t[1:] if isinstance(s, list) and s[0] == 'symbol'}
        for n in names:
            got[lib + ':' + n] = flatten(lib, n, syms)
    got[LIB + ':PCjr_IO_Channel'] = pcjr_symbol()
    return got


def sym_pins(sym):
    """number -> (x, y, angle) of the connection point, symbol coordinates (y up); units 0 and 1."""
    out = {}
    for sub in findall(sym, 'symbol'):
        m = re.search(r'_(\d+)_(\d+)$', str(sub[1]))
        if m and m.group(1) not in ('0', '1'):
            continue
        for p in findall(sub, 'pin'):
            at = find(p, 'at')
            out[str(find(p, 'number')[1])] = (float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0)
    return out

# --- schematic ----------------------------------------------------------------------------------


class Sheet:
    def __init__(self):
        self.items, self.npwr = [], 0

    def prop(self, k, v, x, y, hide=False, ang=0):
        e = ['property', Q(k), Q(v), ['at', x, y, ang]]
        eff = ['effects', ['font', ['size', 1.27, 1.27]]]
        if hide:
            eff.append(['hide', 'yes'])
        return e + [eff]

    def symbol(self, lib_id, ref, value, x, y, rot=0, fp='', fields=(), power=False, key=None, bom=True,
               hide_value=False, top=6.0):
        u = uid('sym', key or ref)
        if lib_id in TWO_PIN:
            refp = self.prop('Reference', ref, x + 3.81, y - 1.27)
            valp = self.prop('Value', value, x + 3.81, y + 1.27)
            for p_ in (refp, valp):
                p_[-1].append(['justify', 'left'])
        else:
            refp = self.prop('Reference', ref, x, y - top - (0 if power else 2.54), hide=power)
            valp = self.prop('Value', value, x, y + top if power else y - top, hide=hide_value)
        e = ['symbol', ['lib_id', Q(lib_id)], ['at', x, y, rot], ['unit', 1], ['exclude_from_sim', 'no'],
             ['in_bom', 'no' if power or not bom else 'yes'], ['on_board', 'yes'], ['dnp', 'no'], ['uuid', u],
             refp, valp,
             self.prop('Footprint', fp, x, y, hide=True), self.prop('Datasheet', '', x, y, hide=True)]
        for k, v in fields:
            e.append(self.prop(k, v, x, y, hide=True))
        e.append(['instances', ['project', Q(NAME), ['path', Q('/' + ROOT), ['reference', Q(ref)], ['unit', 1]]]])
        self.items.append(e)
        return u

    def wire(self, x1, y1, x2, y2):
        self.items.append(['wire', ['pts', ['xy', x1, y1], ['xy', x2, y2]], ['stroke', ['width', 0], ['type', 'default']],
                           ['uuid', uid('w', x1, y1, x2, y2)]])

    def label(self, name, x, y, ang):
        just = {0: ['justify', 'left', 'bottom'], 90: ['justify', 'left', 'bottom'],
                180: ['justify', 'right', 'bottom'], 270: ['justify', 'right', 'bottom']}[ang]
        self.items.append(['label', Q(name), ['at', x, y, ang], ['fields_autoplaced', 'yes'],
                           ['effects', ['font', ['size', 1.27, 1.27]], just], ['uuid', uid('l', name, x, y)]])

    def nc(self, x, y):
        self.items.append(['no_connect', ['at', x, y], ['uuid', uid('nc', x, y)]])

    def power(self, net, x, y, out_ang, flag=False, quiet=False):
        """A power symbol (or PWR_FLAG) at x,y with its body pointing out_ang (sheet degrees)."""
        self.npwr += 1
        if flag:
            lib, rot = 'power:PWR_FLAG', {90: 0, 270: 180, 180: 90, 0: 270}[out_ang]
        elif net == 'GND':
            lib, rot = 'power:GND', {270: 0, 90: 180, 180: 270, 0: 90}[out_ang]
        else:
            lib, rot = 'power:' + net, {90: 0, 270: 180, 180: 90, 0: 270}[out_ang]
        self.symbol(lib, '#%s%02d' % ('FLG' if flag else 'PWR', self.npwr), 'PWR_FLAG' if flag else net, x, y, rot,
                    power=True, key=('pwr', self.npwr), hide_value=quiet, top=3.81)

    def text(self, s, x, y, size=1.27):
        self.items.append(['text', Q(s), ['exclude_from_sim', 'no'], ['at', x, y, 0],
                           ['effects', ['font', ['size', size, size]], ['justify', 'left', 'top']], ['uuid', uid('t', s[:40])]])


OUT = {0: (-1, 0, 180), 180: (1, 0, 0), 90: (0, 1, 270), 270: (0, -1, 90)}   # pin angle -> outward dx, dy, label angle


def place(sh, syms, part, x, y):
    sym = syms[part.lib_id]
    fields = [('Description', part.desc)]
    if part.bom:
        fields += [('MPN', part.mpn), ('Manufacturer', part.mfr), ('LCSC', part.lcsc)]
    pins = sym_pins(sym)
    span = max(abs(py) for _, py, _ in pins.values()) if pins else 0
    sh.symbol(part.lib_id, part.ref, part.value, x, y, 0, part.fp, fields, bom=part.bom, top=span + 3.81)
    for num, (px, py, ang) in sym_pins(sym).items():
        cx, cy = round(x + px, 2), round(y - py, 2)
        net = part.pins.get(num)
        if net is None:
            sh.nc(cx, cy)
            continue
        dx, dy, lang = OUT[int(ang) % 360]
        ex, ey = round(cx + dx * 2.54, 2), round(cy + dy * 2.54, 2)
        sh.wire(cx, cy, ex, ey)
        if net in POWER:
            sh.power(net, ex, ey, lang, quiet=part.ref in ('J1', 'J2'))   # 2.54 mm pin pitch: no room for text
        else:
            sh.label(net, ex, ey, lang)
        if (part.ref, num) in FLAGS:
            fx, fy = round(ex + dy * 2.54, 2), round(ey - dx * 2.54, 2)        # beside the stub end
            sh.wire(ex, ey, fx, fy)
            sh.power(net, fx, fy, {0: 90, 180: 90, 90: 0, 270: 0}[lang], flag=True)


NOTES = [
    'PCjr I/O channel pinout: IBM PCjr Technical Reference p.2-22; the jr-IDE (retrotronics.org) and BackBit',
    'PCjr 512KB sidecars agree on all 60 pins. Rows A/B as there; the AMP pair passes every pin through.',
    '-CARD SLCTD (Tech Ref p.2-28): pulled down open-collector by an adapter selected with address and IO/-M;',
    'the card drives it from its AEN pin in PCjr mode. ISA CLK is held low so the card reads a stopped clock.',
    'A stock PCjr routes D0000-EFFFF to the cartridge slots only (ZM56): jumper the card ROM to CC000 or C8000.',
    'Power: TPS2116 priority mode - USB-C (VIN1) whenever present, else the PCjr +5V (VIN2, ~400 mA for all',
    'sidecars). The card takes +5V through its own diode; the mux blocks reverse current into either source.',
]


def make_sch(syms):
    sh = Sheet()
    pos = {'J1': (80, 110), 'J2': (230, 110), 'J3': (60, 225), 'F1': (110, 205), 'R1': (95, 240), 'R2': (110, 240),
           'U1': (170, 215), 'R3': (140, 240), 'R4': (150, 255), 'C1': (130, 205), 'C2': (190, 245),
           'C3': (215, 205), 'C4': (230, 205), 'R5': (310, 160), 'R6': (250, 205), 'D1': (265, 215),
           'H1': (300, 205), 'H2': (320, 205)}
    for p in PARTS:
        x, y = (round(v / 2.54) * 2.54 for v in pos[p.ref])
        place(sh, syms, p, round(x, 2), round(y, 2))
    for i, line in enumerate(NOTES):
        sh.text(line, 287.02, 40.64 + i * 5.08)
    sch = ['kicad_sch', ['version', 20250114], ['generator', Q('eeschema')], ['generator_version', Q('9.0')],
           ['uuid', Q(ROOT)], ['paper', Q('A3')],
           ['title_block', ['title', Q('FujiNet PCjr adapter')], ['date', Q('2026-11-28')], ['rev', Q('0')],
            ['company', Q('FujiNet')],
            ['comment', 1, Q('Generated by tools/gen.py - edit that, not this file')],
            ['comment', 2, Q('Universal-proto-v1 ISA card on the IBM PCjr I/O channel (sidecar), pass-through')]],
           ['lib_symbols'] + [syms[k] for k in sorted(syms)]]
    sch += sh.items
    sch += [['sheet_instances', ['path', Q('/'), ['page', Q('1')]]], ['embedded_fonts', 'no']]
    open(SCH, 'w').write(dump(sch) + '\n')


def netlist():
    """(ref, pad) -> net name, from KiCad's own netlist of the schematic."""
    fn = os.path.join(tempfile.gettempdir(), 'pcjr-adapter.net')
    subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadsexpr', '-o', fn, SCH],
                   check=True, capture_output=True)
    t = parse(open(fn).read())
    out = {}
    for n in findall(find(t, 'nets'), 'net'):
        name = str(find(n, 'name')[1])
        for nd in findall(n, 'node'):
            out[(str(find(nd, 'ref')[1]), str(find(nd, 'pin')[1]))] = name
    return out

# --- board --------------------------------------------------------------------------------------


OX, OY = 100.0, 60.0            # body top-left on the page
W, H = 101.6, 40.0              # body; the ISA tab rises above y = 0
TAB_TOP = -8.89
PLACE = {                       # ref: (x, y, rot), body coordinates
    'J2': (12.7, -5.08, 180), 'J1': (13.97, H - 11.43, 0),
    'J3': (W - 3.2, 16.0, 90),  # HRO's edge line is at footprint y +3.19: the face sits on the edge
    'R2': (91.4, 11.8, 90), 'F1': (91.4, 16.6, 90), 'R1': (91.4, 21.4, 90),
    'C1': (87.6, 12.4, 90), 'R3': (87.6, 16.6, 90), 'R4': (87.6, 20.2, 90),
    'U1': (84.0, 16.6, 180),    # VIN1 (pin 3) faces the USB-C, VIN2 (pin 6) the PCjr side
    'C3': (80.4, 13.0, 90), 'C4': (80.4, 16.6, 90), 'C2': (80.4, 20.2, 90),
    'R6': (75.0, 13.0, 90), 'D1': (75.0, 16.6, 90),
    'R5': (40.64, 3.2, 90), 'H1': (5.08, 6.0, 0), 'H2': (W - 5.08, 6.0, 0),
}
SMALL = re.compile(r'_0603_|SOT-583|Fuse_1206')
REF_ON_FAB = {'J3'}             # no room on the silk between the USB-C and F1


def instance(part, nets):
    x, y, rot = PLACE[part.ref]
    x, y = OX + x, OY + y
    fp = load_fp(part.fp.split(':')[1])
    for i, e in enumerate(fp):
        if isinstance(e, list) and e and e[0] == 'fp_text' and e[1] in ('reference', 'value'):
            fp[i] = ['property', Q('Reference' if e[1] == 'reference' else 'Value'), e[2]] + e[3:]
    out = ['footprint', Q(part.fp), ['layer', Q('F.Cu')], ['uuid', uid('fp', part.ref)],
           ['at', x, y, rot] if rot else ['at', x, y]]
    for k in ('descr', 'tags'):
        e = find(fp, k)
        if e:
            out.append(e)
    fields = {'Reference': part.ref, 'Value': part.value, 'Footprint': part.fp, 'Datasheet': '',
              'Description': part.desc}
    if part.bom:
        fields.update({'MPN': part.mpn, 'Manufacturer': part.mfr, 'LCSC': part.lcsc})
    done = set()
    for pr in findall(fp, 'property'):
        k = str(pr[1])
        if True:
            pr = copy.deepcopy(pr)
            if k in fields:
                pr[2] = Q(fields[k])
            at = find(pr, 'at')
            ang = (float(at[3]) if len(at) > 3 else 0) + rot
            at[:] = ['at', float(at[1]), float(at[2]), ang % 360]
            pr = [e for e in pr if not (isinstance(e, list) and e and e[0] == 'uuid')]
            pr.insert(3, ['uuid', uid(part.ref, 'prop', k)])
            if k == 'Reference' and SMALL.search(part.fp):
                pr = [e for e in pr if not (isinstance(e, list) and e and e[0] == 'effects')]
                pr.append(['effects', ['font', ['size', 0.8, 0.8], ['thickness', 0.12]]])
            if k == 'Reference' and part.ref in REF_ON_FAB:
                pr = [['layer', Q('F.Fab')] if isinstance(e, list) and e and e[0] == 'layer' else e for e in pr]
            out.append(pr)
            done.add(k)
    for k, v in fields.items():
        if k not in done:
            out.append(['property', Q(k), Q(v), ['at', 0, 0, rot], ['layer', Q('F.Fab')], ['hide', 'yes'],
                        ['uuid', uid(part.ref, 'prop', k)], ['effects', ['font', ['size', 1.27, 1.27], ['thickness', 0.15]]]])
    out += [['path', Q('/' + str(uid('sym', part.ref)))], ['sheetname', Q('/')], ['sheetfile', Q(NAME + '.kicad_sch')]]
    attr = find(fp, 'attr')
    a = list(attr) if attr else ['attr', 'smd']
    if not part.bom and 'exclude_from_bom' not in a:
        a.append('exclude_from_bom')
    out.append(a)
    for e in fp[2:]:
        if not isinstance(e, list) or not e:
            continue
        if e[0] in ('version', 'generator', 'generator_version', 'layer', 'descr', 'tags', 'property', 'attr',
                    'uuid', 'embedded_fonts'):
            continue
        e = copy.deepcopy(e)
        if e[0] == 'zone':                        # footprint zones are stored in board coordinates
            e = [z for z in e if not (isinstance(z, list) and z and z[0] == 'uuid')]
            e.insert(1, ['uuid', uid(part.ref, 'zone', len(out))])
            zone_points(e, lambda zx, zy: tuple(a + b for a, b in zip((x, y), rot_xy(zx, zy, rot))))
        if e[0] in ('fp_text', 'pad'):
            at = find(e, 'at')
            ang = ((float(at[3]) if len(at) > 3 else 0) + rot) % 360
            at[:] = ['at', float(at[1]), float(at[2])] + ([ang] if ang else [])
        if e[0] == 'pad':
            e = [z for z in e if not (isinstance(z, list) and z and z[0] in ('net', 'uuid'))]
            num = str(e[1])
            if num:
                net = nets.get((part.ref, num))
                if net is None:
                    raise SystemExit('%s pad %s is not in the schematic netlist' % (part.ref, num))
                e.append(['net', Q(net)])
            e.append(['uuid', uid(part.ref, 'pad', num, len(out))])
        out.append(e)
    return out


def gr_line(x1, y1, x2, y2, layer='Edge.Cuts', w=0.1):
    return ['gr_line', ['start', OX + x1, OY + y1], ['end', OX + x2, OY + y2],
            ['stroke', ['width', w], ['type', 'default']], ['layer', Q(layer)], ['uuid', uid('gr', x1, y1, x2, y2, layer)]]


def gr_text(s, x, y, size=1.2, layer='F.SilkS', just=None):
    eff = ['effects', ['font', ['size', size, size], ['thickness', 0.15]]]
    if layer.startswith('B.'):
        eff.append(['justify', 'mirror'])
    return ['gr_text', Q(s), ['at', OX + x, OY + y, 0], ['layer', Q(layer)], ['uuid', uid('txt', s)], eff]


def plane(layer, name, net):
    pts = [(0, TAB_TOP), (W, TAB_TOP), (W, H), (0, H)]        # clipped to the outline, tab included
    return ['zone', ['net', Q(net)], ['net_name', Q(net)], ['layer', Q(layer)], ['uuid', uid('zone', layer)],
            ['name', Q(name)], ['hatch', 'edge', 0.5], ['connect_pads', ['clearance', 0.2]],
            ['min_thickness', 0.25], ['filled_areas_thickness', 'no'],
            ['fill', 'yes', ['thermal_gap', 0.3], ['thermal_bridge_width', 0.4], ['island_removal_mode', 1]],
            ['polygon', ['pts'] + [['xy', OX + x, OY + y] for x, y in pts]]]


def finger_stubs():
    """The ISA +5V and GND fingers sit on the tab's B.Cu between keepouts, where the router finds no room
    for a via: a fixed B.Cu stub from each finger's inner end into the body and a via to its plane."""
    out = []
    jx, jy, _ = PLACE['J2']
    for side, n, net in (('B', 3, '+5V'), ('B', 29, '+5V'), ('B', 1, 'GND'), ('B', 10, 'GND'), ('B', 31, 'GND')):
        x = OX + jx + 76.2 - (n - 1) * PITCH        # pad n at local x -76.2 + (n-1)*2.54, turned 180
        y0, y1 = OY + jy + 3.81, OY + 1.2           # the finger's inner end, a via just inside the body
        out.append(['segment', ['start', x, y0], ['end', x, y1], ['width', 0.6], ['layer', Q('B.Cu')], ['locked', 'yes'],
                    ['net', Q(net)], ['uuid', uid('stub', n)]])
        out.append(['via', ['at', x, y1], ['size', 0.8], ['drill', 0.4], ['layers', Q('F.Cu'), Q('B.Cu')],
                    ['locked', 'yes'], ['net', Q(net)], ['uuid', uid('stubvia', n)]])
    return out


def pad_xy(ref, num):
    part = next(p for p in PARTS if p.ref == ref)
    x, y, rot = PLACE[ref]
    for e in findall(load_fp(part.fp.split(':')[1]), 'pad'):
        if str(e[1]) == num:
            at = find(e, 'at')
            dx, dy = rot_xy(float(at[1]), float(at[2]), rot)
            return OX + x + dx, OY + y + dy
    raise KeyError((ref, num))


FANOUT = [   # (ref, pad, via dx, via dy): +5V SMD pads straight down to the In2 plane
    ('U1', '7', -1.25, 0.0), ('U1', '2', 1.25, 0.0), ('C3', '1', -1.2, 0.0), ('C4', '1', -1.2, 0.0),
    ('R6', '1', 1.2, 0.0),
]


def fanout():
    out = []
    for ref, num, dx, dy in FANOUT:
        x, y = pad_xy(ref, num)
        vx, vy = round(x + dx, 3), round(y + dy, 3)
        out.append(['segment', ['start', x, y], ['end', vx, vy], ['width', 0.3], ['layer', Q('F.Cu')], ['locked', 'yes'],
                    ['net', Q('+5V')], ['uuid', uid('fan', ref, num)]])
        out.append(['via', ['at', vx, vy], ['size', 0.6], ['drill', 0.3], ['layers', Q('F.Cu'), Q('B.Cu')],
                    ['locked', 'yes'], ['net', Q('+5V')], ['uuid', uid('fanvia', ref, num)]])
    return out


def make_pcb(nets):
    tmpl = parse(open(os.path.join(HERE, 'pcb_header.sexpr')).read())
    pcb = ['kicad_pcb'] + tmpl[1:]
    pcb.append(['title_block', ['title', Q('FujiNet PCjr adapter')], ['date', Q('2026-11-28')], ['rev', Q('0')],
                ['company', Q('FujiNet')]])
    for p in PARTS:
        pcb.append(instance(p, nets))
    tab_l, tab_r = 10.16, 91.44                 # the ISA tab's own Edge.Cuts close the gap between these
    pcb += [gr_line(0, 0, tab_l, 0), gr_line(tab_r, 0, W, 0), gr_line(W, 0, W, H), gr_line(W, H, 0, H),
            gr_line(0, H, 0, 0)]
    pcb += [plane('In1.Cu', 'GND_In1', 'GND'), plane('In2.Cu', '+5V_In2', '+5V')]   # sig / GND / +5V / sig
    pcb += finger_stubs() + fanout()
    pcb += [gr_text('FujiNet PCjr adapter Rev0', 45.72, 12.0, 1.5),
            gr_text('ROM: CC000 or C8000 on a PCjr', 45.72, 15.0, 1.0),
            gr_text('USB-C 5V', W - 4.0, 23.5, 0.8),
            gr_text('to the PCjr: receptacle on this side', 50.8, H - 2.0, 1.0, 'B.SilkS')]
    open(PCB, 'w').write(dump(pcb) + '\n')


def main():
    global ROOT
    ROOT = str(uid('root'))
    os.makedirs(PRETTY, exist_ok=True)
    make_pcjr_fp()
    make_isa_fp()
    syms = lib_symbols()
    make_sch(syms)
    erc = subprocess.run(['kicad-cli', 'sch', 'erc', '--severity-all', '--format', 'json', '-o',
                          os.path.join(tempfile.gettempdir(), 'pcjr-erc.json'), SCH], capture_output=True, text=True)
    rep = json.load(open(os.path.join(tempfile.gettempdir(), 'pcjr-erc.json')))
    viol = [v for s in rep.get('sheets', []) for v in s.get('violations', [])]
    for v in viol[:40]:
        print('ERC', v.get('severity'), v.get('type'), '|', v.get('description'), '|',
              '; '.join(i.get('description', '') for i in v.get('items', [])))
    print('ERC violations:', len(viol))
    if viol and not os.environ.get('ERC_OK'):
        raise SystemExit('ERC failed')
    nets = netlist()
    make_pcb(nets)
    print('wrote', os.path.relpath(SCH, PRJ), os.path.relpath(PCB, PRJ))


if __name__ == '__main__':
    main()
