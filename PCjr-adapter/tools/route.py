#!/usr/bin/env python3
"""Route PCjr-adapter.kicad_pcb (from tools/gen.py) with Freerouting, pour GND on the outer
layers, fill, and report what KiCad's DRC still finds.

  1. pcbnew: export exports/PCjr-adapter.dsn (In1/In2 are GND planes, 'power' layers in the DSN)
  2. Freerouting 2.4.1, headless -> exports/PCjr-adapter.ses
  3. pcbnew: import the session, GND pours on F.Cu and B.Cu over the body, fill, save

Usage: python3 tools/route.py [--passes N] [--jar PATH]
"""
import argparse, json, os, re, subprocess, sys, tempfile
import pcbnew
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen as G

PCB, EXP = G.PCB, os.path.join(tempfile.gettempdir(), 'pcjr-adapter-route')   # DSN/SES/log: scratch


def pour(board, layer, name):
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    z.SetNetCode(board.GetNetInfo().GetNetItem('GND').GetNetCode())
    z.SetZoneName(name)
    z.SetAssignedPriority(0)
    z.SetLocalClearance(pcbnew.FromMM(0.2))
    z.SetMinThickness(pcbnew.FromMM(0.25))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)    # small SMD GND pads take one spoke at most
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    ol = z.Outline()
    ol.NewOutline()
    for x, y in ((0, G.TAB_TOP), (G.W, G.TAB_TOP), (G.W, G.H), (0, G.H)):   # the outline clips it
        ol.Append(pcbnew.FromMM(G.OX + x), pcbnew.FromMM(G.OY + y))
    board.Add(z)


def stitch(pitch=4.0, edge=1.5):
    """GND stitching vias over the body tie the outer pours to In1; KiCad's DRC drops any that collide."""
    from sexpr import parse, dump, find, findall, Q
    t = parse(open(PCB).read())
    vias = []
    y, row = edge + pitch / 2, 0
    while y < G.H - edge:
        x = edge + (pitch / 2 if row % 2 else 0) + pitch / 2
        while x < G.W - edge:
            u = G.uid('stitch', round(x, 2), round(y, 2))
            vias.append(['via', ['at', round(G.OX + x, 3), round(G.OY + y, 3)], ['size', 0.6], ['drill', 0.3],
                         ['layers', Q('F.Cu'), Q('B.Cu')], ['locked', 'yes'], ['net', Q('GND')], ['uuid', u]])
            x += pitch
        y += pitch
        row += 1
    open(PCB, 'w').write(dump(t + vias) + '\n')
    for _ in range(4):
        d = drc()
        bad = {i['uuid'] for v in d.get('violations', []) for i in v.get('items', [])}
        t = parse(open(PCB).read())
        keep = [e for e in t if not (isinstance(e, list) and e and e[0] == 'via' and str(find(e, 'uuid')[1]) in bad
                                     and str(find(e, 'uuid')[1]).startswith(tuple(str(v[-1][1])[:8] for v in vias)))]
        dropped = len(t) - len(keep)
        open(PCB, 'w').write(dump(keep) + '\n')
        if not dropped:
            break
    t = parse(open(PCB).read())
    mine = {str(v[-1][1]) for v in vias}
    print('stitching vias kept:', sum(1 for e in t if isinstance(e, list) and e and e[0] == 'via'
                                      and str(find(e, 'uuid')[1]) in mine), 'of', len(vias))


def drc():
    fn = os.path.join(tempfile.gettempdir(), 'pcjr-adapter-route-drc.json')
    subprocess.run(['kicad-cli', 'pcb', 'drc', '--schematic-parity', '--refill-zones', '--severity-all',
                    '--format', 'json', '-o', fn, PCB], capture_output=True)
    return json.load(open(fn))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--passes', type=int, default=30)
    ap.add_argument('--jar', default=os.path.expanduser('~/.local/share/freerouting/freerouting-2.4.1.jar'))
    a = ap.parse_args()
    os.makedirs(EXP, exist_ok=True)
    dsn, ses = os.path.join(EXP, G.NAME + '.dsn'), os.path.join(EXP, G.NAME + '.ses')
    board = pcbnew.LoadBoard(PCB)
    assert pcbnew.ExportSpecctraDSN(board, dsn)
    if os.path.exists(ses):
        os.remove(ses)
    with open(os.path.join(EXP, 'freerouting.log'), 'w') as log:
        subprocess.run(['java', '-jar', a.jar, '-de', dsn, '-do', ses, '-mp', str(a.passes), '--gui.enabled=false'],
                       stdout=log, stderr=subprocess.STDOUT, timeout=3600, check=True)
    txt = open(os.path.join(EXP, 'freerouting.log')).read()
    m = re.findall(r'final score: ([\d.]+) \((\d+) unrouted and (\d+) violations\)', txt)
    board = pcbnew.LoadBoard(PCB)
    assert pcbnew.ImportSpecctraSES(board, ses)
    pour(board, pcbnew.F_Cu, 'GND_top')
    pour(board, pcbnew.B_Cu, 'GND_bottom')
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(PCB, board)
    stitch()
    board = pcbnew.LoadBoard(PCB)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(PCB, board)
    d = drc()
    print('freerouting:', m[-1] if m else '?')
    for k in ('violations', 'unconnected_items', 'schematic_parity'):
        v = d.get(k, [])
        kinds = {}
        for x in v:
            kinds[x['type']] = kinds.get(x['type'], 0) + 1
        print(k, len(v), kinds)
    for x in d.get('violations', [])[:20]:
        print(' ', x['severity'], x['type'], '|', x['description'][:70], '|',
              '; '.join(i['description'][:50] for i in x.get('items', [])))


if __name__ == '__main__':
    main()
