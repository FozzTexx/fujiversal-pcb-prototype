#!/usr/bin/env python3
"""Fab outputs for the routed PCjr-adapter.kicad_pcb: JLCPCB gerbers + drills (zip), BOM and CPL for
the SMD parts, and the schematic PDF, all in exports/.

JLCPCB places each part by the EasyEDA footprint of its LCSC code, so the CPL adds a correction measured
per (footprint, LCSC) against our footprints (rotation CCW in degrees, EasyEDA origin in our footprint
frame, +y down). J1 (the AMP pair) and J2 (the ISA socket) are fitted by hand.

Usage: python3 tools/export.py
"""
import csv, math, os, shutil, subprocess, sys, tempfile, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen as G

EXP = os.path.join(G.PRJ, 'exports')
JLC = {   # (footprint, LCSC) -> (rotation correction, (dx, dy) mm)
    ('R_0603_1608Metric', 'C23186'): (0, (0, 0)), ('R_0603_1608Metric', 'C4216'): (0, (0, 0)),
    ('R_0603_1608Metric', 'C25804'): (0, (0, 0)), ('R_0603_1608Metric', 'C21190'): (0, (0, 0)),
    ('R_0603_1608Metric', 'C23228'): (0, (0, 0)), ('C_0603_1608Metric', 'C19702'): (0, (0, 0)),
    ('C_0603_1608Metric', 'C14663'): (0, (0, 0)),
    ('LED_0603_1608Metric', 'C2286'): (0, (0, 0)),          # cathode-matched (FujiNet-TRS80M1 Rev0's table)
    ('Fuse_1206_3216Metric', 'C269119'): (0, (0, 0)),
    ('USB_C_Receptacle_HRO_TYPE-C-31-M-12', 'C165948'): (0, (0, -1.414)),
    ('SOT-583-8', 'C3235557'): (270, (0, 0)),                # EasyEDA's SOT-583 has its pins along x
}
LAYERS = 'F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts'


def run(*a):
    subprocess.run(a, check=True, capture_output=True)


def gerbers():
    tmp = tempfile.mkdtemp(prefix='pcjr-gerbers-')
    run('kicad-cli', 'pcb', 'export', 'gerbers', '--layers', LAYERS, '--no-protel-ext', '--check-zones',
        '-o', tmp + '/', G.PCB)
    run('kicad-cli', 'pcb', 'export', 'drill', '--excellon-separate-th', '--generate-map', '--map-format', 'gerberx2',
        '-o', tmp + '/', G.PCB)
    zp = os.path.join(EXP, G.NAME + '-gerbers.zip')
    with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(tmp)):
            z.write(os.path.join(tmp, f), f)
    shutil.rmtree(tmp)
    return zp


def bom_cpl():
    parts = [p for p in G.PARTS if p.bom and p.lcsc]
    with open(os.path.join(EXP, G.NAME + '-BOM-JLCPCB.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['Comment', 'Designator', 'Footprint', 'LCSC Part #'])
        groups = {}
        for p in parts:
            groups.setdefault((p.value, p.fp.split(':')[1], p.lcsc), []).append(p.ref)
        for (val, fp, lcsc), refs in sorted(groups.items(), key=lambda kv: kv[1][0]):
            w.writerow([val, ','.join(refs), fp, lcsc])
    pos = os.path.join(tempfile.gettempdir(), 'pcjr-adapter-pos.csv')
    run('kicad-cli', 'pcb', 'export', 'pos', '--format', 'csv', '--units', 'mm', '--side', 'front', '-o', pos, G.PCB)
    rows = {r['Ref']: r for r in csv.DictReader(open(pos))}
    with open(os.path.join(EXP, G.NAME + '-CPL-JLCPCB.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['Designator', 'Mid X', 'Mid Y', 'Layer', 'Rotation'])
        for p in parts:
            r = rows[p.ref]
            corr, (dx, dy) = JLC[(p.fp.split(':')[1], p.lcsc)]
            rot = float(r['Rot'])
            t = math.radians(rot)
            x = float(r['PosX']) + dx * math.cos(t) + dy * math.sin(t)       # .pos is Y up, the footprint frame Y down
            y = float(r['PosY']) + dx * math.sin(t) - dy * math.cos(t)
            w.writerow([p.ref, '%.4fmm' % x, '%.4fmm' % y, 'Top', '%g' % ((rot + corr) % 360)])
    return len(parts)


def main():
    os.makedirs(EXP, exist_ok=True)
    zp = gerbers()
    n = bom_cpl()
    run('kicad-cli', 'sch', 'export', 'pdf', '-o', os.path.join(EXP, G.NAME + '-schematic.pdf'), G.SCH)
    print('wrote', os.path.relpath(zp, G.PRJ), '+ BOM/CPL (%d SMD parts) + schematic PDF' % n)


if __name__ == '__main__':
    main()
