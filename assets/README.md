# NEXUS TOOLX Visual Identity and Asset Index

This folder contains the photo-free README hero, the palette/motion specification and preview galleries generated from the supplied artwork archive.

## Gallery inventory

The three compact galleries embed thumbnail previews for **all 105 supplied visual artwork variants**:

| Gallery | Preview families |
|---|---|
| [Brand and Agents](showcase/brand-and-agents.gallery.svg) | Brand/logo variants, dark/light and mono treatments, roster visuals and 13 specialist icon families |
| [Architecture and UI](showcase/architecture-and-ui.gallery.svg) | Signal animation, deep-space/neural backgrounds, section banners, dividers, documentation header, animated architecture/trust diagrams and static fallbacks |
| [Registry and Security](showcase/registry-and-security.gallery.svg) | Global, Temporary and Quarantine registry art plus untrusted, analyzed, tested, verified, approved, pending, quarantined, rejected and revoked states |
| [Social Preview](showcase/social-preview.svg) | Supplied social-preview variants |
| [README Hero](readme-hero.svg) | Original geometric, photo-free header illustration |

**Preview limitation:** these gallery SVGs embed compact thumbnails for README presentation. They are not a substitute for the original full-resolution asset sources from the uploaded ZIP.

## Palette

| Token | Hex | Semantic use |
|---|---|---|
| Obsidian | #080D1B | Primary background |
| Deep Navy | #111C33 | Elevated panels |
| Quantum Cyan | #27D9FF | Active flows and primary accents |
| Neural Violet | #8B6CFF | Orchestration and secondary signal |
| Signal Mint | #36E6B0 | VERIFIED / APPROVED only |
| Ice White | #F4F7FC | Primary text |
| Muted Blue | #91A3C2 | Secondary text and grid lines |
| Warning Amber | #FFBE55 | Pending / caution |
| Danger Red | #FF5C75 | Blocked / rejected / revoked |

## Motion and status rules

- Active paths use cyan/violet motion.
- VERIFIED and APPROVED states may use mint.
- Pending states use amber; they are not approved.
- Blocked, denied, quarantined, rejected and revoked paths remain static and dashed.
- Respect reduced-motion preferences for decorative artwork.
- Never colour an untrusted or quarantined asset as a verified success state.
- The original header artwork is geometric vector artwork and contains no personal photograph.

## README usage

The main README embeds the hero and preview galleries and uses native Mermaid flowcharts and charts for the architecture, request lifecycle, trust lifecycle, registry routing, federation, workflow, memory and CI maps.

All product implementation and compatibility claims should remain grounded in the repository documentation; artwork is decorative and does not imply a feature is implemented or tested.
