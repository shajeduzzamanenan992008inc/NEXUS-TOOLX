# NEXUS TOOLX assets

Single root asset directory for the NEXUS TOOLX brand, README/docs artwork and dashboard visuals.
Palette: Obsidian `#080D1B`, Deep Navy `#111C33`, Quantum Cyan `#27D9FF`, Neural Violet `#8B6CFF`, Signal Mint `#36E6B0`, Ice White `#F4F7FC`, Muted Blue `#91A3C2`, Warning Amber `#FFBE55`, Danger Red `#FF5C75`.

| Folder | Contents |
|---|---|
| `brand/` | Icon, horizontal and vertical logos (dark, light, mono-black, mono-white; SVG + transparent PNG), favicon (SVG/PNG/ICO), app icons, `brand-identity-reference` |
| `banners/` | README hero (animated), section banners, docs header, dividers |
| `agents/` | Icon family for the 13 profiles in `agents/specialists/roster.py` (SVG + PNG) and `agent-roster` overview |
| `registry/` | Global, Temporary and Quarantine registry cards (wording from `registry/registries.py`) |
| `security/` | Trust-state badges: untrusted, analyzed, tested, verified, approved, quarantined, revoked, rejected, pending |
| `flowcharts/animated/` | Animated SVG flowcharts; static PNG fallbacks live in `flowcharts/architecture/` and `flowcharts/workflows/` |
| `backgrounds/`, `previews/` | Tileable-style backgrounds; 1200x630 social preview |

## Rules
- Signals: cyan/violet = active flow, mint = success, amber = warning/pending, red = danger. Blocked, denied, rejected and revoked paths are static and dashed.
- Every animated connection has its own `animateMotion` (linked by `data-for`); moving parts carry `class="mv"` and are hidden under `prefers-reduced-motion`.
- Mint and the filled style are reserved for VERIFIED and APPROVED. Quarantined or unverified tools never use them.
- All lettering is outlined from Sora Bold and JetBrains Mono (SIL OFL); glyphs come from Lucide (ISC). See `THIRD_PARTY_NOTICES.md`.
- No assets depict features that are not implemented in this repository.
