# Mission 32.1 — 10 REA Capability Parity

## Result

- **Native alternatives, execution wiring, and explicit capability boundaries: PASS** (6 behavioral tests).
- **Live proprietary REA parity: BLOCKED / NOT CLAIMED** — `ida`, `hopper`, and `jeb` are not installed and are not authorized for download or redistribution. Parity is partial: only the documented native replacements are available, and all other proprietary-dependent capabilities are explicitly unsupported.

## Test execution

`tests/test_mission32_rea_alternatives.py` contains **6 test functions**, all executed in the final targeted run (`scratchpad/m321_targeted_final.log`):

```text
....................ssss................................................ [ 84%]
.............                                                            [100%]
...
EXIT:0
```

The targeted run collected 85 tests (81 passed + 4 PostgreSQL skips), exit 0; all 6 REA alternative tests passed. The final full suite (236 items = 232 passed + 4 skipped, exit 0) also passed all 6; full-suite evidence is in `04_FULL_REGRESSION.md`.

The tests verify:

1. `test_exactly_three_proprietary_binaries_identified_with_licensing_and_references` — exactly three proprietary binaries (`ida`, `hopper`, `jeb`) identified with licensing and dependency-reference metadata;
2. `test_provider_inventory_never_reports_proprietary_as_available_or_verified` — provider inventory never marks them available or verified;
3. `test_compatible_native_replacements_read_and_search_bytes` — compatible native byte read/search replacements work with bounded output;
4. `test_native_replacements_enforce_scope_bounds_and_safe_paths` — replacements enforce scope bounds and reject unsafe paths;
5. `test_unsupported_capabilities_are_explicit_and_not_claimed_implemented` — explicitly unsupported capabilities (for example `hopper.address_to_file_offset`, JEB decompilation/project tools, IDA guidance tools) are reported and never claimed implemented;
6. `test_native_replacements_are_registered_seeded_and_executable_via_api` — real wiring proof:
   - every exported handler in `NATIVE_REPLACEMENT_HANDLERS` resolves through `get_native_handler()` after `register_re_handlers()`;
   - seeding creates two global records in namespace `nexus.re.native` (`read_file_bytes`, `search_file_bytes`) with `source="native"`, `trust_status="APPROVED"`, `execution_status="enabled"`, and `compatibility["compatible_replacement_for"]` set to `hopper.read_bytes` / `hopper.search_bytes`;
   - `GET /api/v1/reverse-engineering/providers` returns `proprietary_alternatives` with count 3, the three binaries, and explicit unsupported list;
   - `POST /api/v1/tools/{id}/execute` runs both replacements through the real executor/API (`sandbox_mode="native_trusted"`), returning the exact requested byte slice and wildcard search matches with offsets; the MCP provider tool also exposes `proprietary_alternatives`.

## Honest parity boundary

No proprietary REA binary is present on this host. No live parity run against `ida`, `hopper`, or `jeb` was performed, and no download or redistribution was attempted. The verified deliverable is the native byte read/search replacement path wired into seeding, the API, the MCP provider report, and the real executor, plus explicit unsupported-capability reporting. Capabilities not covered by the native replacements remain unsupported and are not claimed as proprietary parity. Full REA parity has not been demonstrated and remains BLOCKED pending licensed proprietary installations or additional approved native implementations.
