## 3D models

`tools/set_models.py` points every footprint at `${KIPRJMOD}/3d/<file>`, so the board renders without
KiCad's optional model package.

| File | Source | Licence |
|---|---|---|
| `C_0603_1608Metric`, `R_0603_1608Metric`, `LED_0603_1608Metric`, `Fuse_1206_3216Metric`, `SOT-583-8` (.step) | KiCad `kicad-packages3D`, as bundled with the FujiNet-TRS80M1 and FujiNet-O2 Rev0 boards (fujinet-hardware) | CC-BY-SA 4.0 with the KiCad library exception |
| `IDC-Header_2x30_P2.54mm_Vertical`, `PinSocket_2x30_P2.54mm_Vertical` (.step) | KiCad `kicad-packages3D`, tag 9.0.0. Stand-ins for the AMP 532773-2 pin shroud (top) and 532771-2 receptacle (bottom), for which no model could be fetched; the real AMP body is longer (96.52 mm, the silkscreen outline) | CC-BY-SA 4.0 with the KiCad library exception |
| `USB-C_HRO_TYPE-C-31-M-12.step` | HRO model via LCSC/EasyEDA C165948, as bundled with FujiNet-TRS80M1 Rev0 | vendor model |
| `ISA_8bit_Socket_Straddle.wrl` | Stand-in written by `tools/set_models.py`: a 62-position 0.1" straddle-mount card-edge socket (EDAC 341 class) on the tab | this project |

The mounting holes need no model.
