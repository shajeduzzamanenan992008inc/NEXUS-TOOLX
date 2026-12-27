# nexus-toolx (npm launcher)

Thin Node launcher for the NEXUS TOOLX Python CLI. It finds a NEXUS TOOLX
checkout (`NEXUS_TOOLX_ROOT` or the current directory's parents), chooses Python
3.12+, and runs `main.py <command>`.

```bash
npx nexus-toolx setup
```

The package is not published to the npm registry yet. From a checkout you can
test the launcher with `npm pack ./npm/nexus-toolx` and install the tarball
locally. See `docs/install.md` for full installation documentation.
