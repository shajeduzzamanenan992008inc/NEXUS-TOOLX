# NEXUS TOOLX Visual Identity & Asset Index

This directory contains the repository's first-party visual identity and documentation artwork. The complete asset tree was enumerated from Git: **112 files total**, comprising **111 visual files** and this guide.

## Asset inventory

| Directory | Files | Contents |
|---|---:|---|
| `agents/` | 28 | 13 specialist icon families, each with SVG and PNG variants, plus the roster artwork |
| `animations/` | 1 | Animated logo signal |
| `backgrounds/` | 2 | Deep-space grid and neural mesh |
| `banners/` | 10 | Six section banners, hero variants, docs header and dividers |
| `brand/` | 34 | Horizontal, vertical and icon marks; dark/light/monochrome variants; favicon and app icons; identity reference |
| `flowcharts/` | 4 | Animated architecture/trust diagrams and static PNG versions |
| `previews/` | 2 | Social preview in SVG and PNG |
| `registry/` | 6 | Global, Temporary and Quarantine artwork in SVG and PNG |
| `security/` | 18 | Nine trust states in SVG and PNG |
| `showcase/` | 5 | Asset showcase sheets and social preview |
| Root | 1 | Photo-free README hero |
| **Visual total** | **111** | **All visual files are referenced by the root README asset catalogue** |

The root README uses selected assets as primary presentation artwork and places the full original asset inventory in a collapsible catalogue. SVG and PNG variants are individually referenced; `favicon.ico` is linked because GitHub Markdown does not reliably display ICO files.

## Brand palette

| Token | Hex | Semantic use |
|---|---|---|
| Obsidian | `#080D1B` | Primary background |
| Deep Navy | `#111C33` | Elevated panels |
| Quantum Cyan | `#27D9FF` | Active flows and primary accents |
| Neural Violet | `#8B6CFF` | Orchestration and secondary signal |
| Signal Mint | `#36E6B0` | VERIFIED / APPROVED only |
| Ice White | `#F4F7FC` | Primary text |
| Muted Blue | `#91A3C2` | Secondary text and grid lines |
| Warning Amber | `#FFBE55` | Pending / caution |
| Danger Red | `#FF5C75` | Blocked / rejected / revoked |

## Motion and status rules

- Active paths use cyan/violet motion.
- VERIFIED and APPROVED states may use mint.
- Pending states use amber; pending is not approved.
- Blocked, denied, quarantined, rejected and revoked paths remain static and dashed.
- Respect reduced-motion preferences for decorative artwork.
- Never represent an untrusted or quarantined asset as a verified success state.
- The README hero artwork is geometric vector artwork; no personal photograph is used.

## Usage

- Prefer SVG for scalable documentation artwork and animated diagrams.
- Use PNG variants where a static image or raster-compatible context is needed.
- Use the horizontal dark/light/monochrome logo appropriate to the background.
- Use specialist icons consistently with the role names in `agents/specialists/roster.py`.
- Keep original source assets in their existing folders; do not replace the original artwork with low-resolution gallery thumbnails.
- Visual artwork is illustrative. It does not prove that a depicted feature is implemented, enabled, or runtime-verified.

See the [root README](../README.md) for the full product overview, architecture, compatibility notes, setup guide and complete visual asset catalogue.
