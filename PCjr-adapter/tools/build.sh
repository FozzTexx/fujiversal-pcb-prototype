#!/usr/bin/env bash
# Regenerate the PCjr adapter end to end: schematic + unrouted board (ERC must be clean), Freerouting +
# GND pours + stitching (DRC with schematic parity), then the JLCPCB package and schematic PDF in exports/.
# Needs KiCad 10, Python 3, Java + Freerouting 2.4.1 (~/.local/share/freerouting/freerouting-2.4.1.jar).
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
python3 tools/gen.py
python3 tools/route.py
kicad-cli pcb drc --schematic-parity --severity-all --exit-code-violations "$PWD/PCjr-adapter.kicad_pcb" -o /dev/null   # absolute: kicad-cli asserts on a relative schematic path
python3 tools/export.py
