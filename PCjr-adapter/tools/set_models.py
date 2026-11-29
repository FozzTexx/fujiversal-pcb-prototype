#!/usr/bin/env python3
"""Point every footprint at a 3D model bundled in 3d/ (${KIPRJMOD}/3d/...), in the library AND in the
board (routing untouched), so `kicad-cli pcb render` works without KiCad's optional model package.
Writes the ISA socket's stand-in (3d/ISA_8bit_Socket_Straddle.wrl) first.  Sources: 3d/README.md.

Usage: python3 tools/set_models.py
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from sexpr import parse, dump, find, findall, Q
import gen as G

MM = 1 / 2.54                   # VRML unit = 0.1 inch
BOARD = 1.6

# footprint -> [(model file, offset xyz mm, rotate xyz deg)].  KiCad places a model as
# footprint * T(offset) * R(rotate) * v; the offset is in the footprint frame with 3D +y = footprint -y,
# and its rotate-z sign is the reverse of the maths convention.
MODELS = {
    'C_0603_1608Metric': [('C_0603_1608Metric.step', (0, 0, 0), (0, 0, 0))],
    'R_0603_1608Metric': [('R_0603_1608Metric.step', (0, 0, 0), (0, 0, 0))],
    'LED_0603_1608Metric': [('LED_0603_1608Metric.step', (0, 0, 0), (0, 0, 0))],
    'Fuse_1206_3216Metric': [('Fuse_1206_3216Metric.step', (0, 0, 0), (0, 0, 0))],
    'SOT-583-8': [('SOT-583-8.step', (0, 0, 0), (0, 0, 0))],
    'USB_C_Receptacle_HRO_TYPE-C-31-M-12': [('USB-C_HRO_TYPE-C-31-M-12.step', (0, -1.045, 0), (0, 0, 180))],
    # the AMP pair: KiCad's 2x30 box header (pin shroud, top) and 2x30 socket (receptacle, under the
    # board), turned so their odd-pin column runs along our A row and their even column along B
    'PCjr_IO_Channel_2x30_P2.54mm_PassThrough': [
        ('IDC-Header_2x30_P2.54mm_Vertical.step', (0, -2.54, 0), (0, 0, -90)),
        ('PinSocket_2x30_P2.54mm_Vertical.step', (0, -2.54, -BOARD), (180, 0, 90)),
    ],
    'ISA_8bit_Female': [('ISA_8bit_Socket_Straddle.wrl', (0, 0, 0), (0, 0, 0))],
}


def box(x0, x1, y0, y1, z0, z1, rgb, transp=0.0):
    """An axis-aligned box in footprint mm (y down, z up from the top of the board)."""
    pts = [(x, -y, z) for z in (z0, z1) for (x, y) in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    p = ', '.join('%.4f %.4f %.4f' % (x * MM, y * MM, z * MM) for x, y, z in pts)
    return ('Shape { appearance Appearance { material Material { diffuseColor %.2f %.2f %.2f transparency %.1f } }\n'
            ' geometry IndexedFaceSet { coord Coordinate { point [ %s ] } coordIndex [ 0,3,2,1,-1, 4,5,6,7,-1, '
            '0,1,5,4,-1, 1,2,6,5,-1, 2,3,7,6,-1, 3,0,4,7,-1 ] } }\n' % (*rgb, transp, p))


def isa_socket_wrl():
    """62-position 0.1" card-edge socket straddling the tab (EDAC 341-series class): the pads run
    x -76.2..0, the tab's edge is at y +3.81.  A stand-in: no vendor model is used."""
    mid = -BOARD / 2
    out = '#VRML V2.0 utf8\n'
    out += box(-80.6, 4.4, -1.0, 9.5, mid - 4.6, mid + 4.6, (0.12, 0.12, 0.13))      # body, both faces
    out += box(-77.9, 1.7, 9.5, 9.6, mid - 0.95, mid + 0.95, (0.02, 0.02, 0.02))     # card slot
    for k in range(31):                                                              # contacts over the pads
        x = -k * 2.54
        for z0, z1 in ((0.0, 0.25), (-BOARD - 0.25, -BOARD)):
            out += box(x - 0.4, x + 0.4, -1.6, -1.0, z0, z1, (0.85, 0.7, 0.3))
    open(os.path.join(G.PRJ, '3d', 'ISA_8bit_Socket_Straddle.wrl'), 'w').write(out)


def model_elems(name):
    out = []
    for f, off, rot in MODELS.get(name, []):
        out.append(['model', Q('${KIPRJMOD}/3d/' + f), ['offset', ['xyz', *off]], ['scale', ['xyz', 1, 1, 1]],
                    ['rotate', ['xyz', *rot]]])
    return out


def strip_models(e):
    return [x for x in e if not (isinstance(x, list) and x and x[0] == 'model')]


def main():
    isa_socket_wrl()
    for fn in os.listdir(G.PRETTY):
        name = fn[:-len('.kicad_mod')]
        p = os.path.join(G.PRETTY, fn)
        fp = strip_models(parse(open(p).read()))
        tail = fp.pop() if fp and fp[-1] == ['embedded_fonts', 'no'] else None
        fp += model_elems(name) + ([tail] if tail else [])
        open(p, 'w').write(dump(fp) + '\n')
    t = parse(open(G.PCB).read())
    for i, e in enumerate(t):
        if isinstance(e, list) and e and e[0] == 'footprint':
            name = str(e[1]).split(':')[1]
            t[i] = strip_models(e) + model_elems(name)
    open(G.PCB, 'w').write(dump(t) + '\n')
    print('models set for', sorted(MODELS))


if __name__ == '__main__':
    main()
