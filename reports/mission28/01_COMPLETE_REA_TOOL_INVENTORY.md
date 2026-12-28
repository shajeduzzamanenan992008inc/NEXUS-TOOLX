# Mission 28 — Complete REA-Derived Tool Inventory

Generated: 2026-12-28T03:18:51.097899+00:00

Source reference: `https://github.com/morluto/rea` (observed reconciliation HEAD `a155cecd96e1b93a838cc278d74d9c9b45b06276`; vendored package `rea-agents@7.1.0`).
Local vendored tree: 6,069 files under `src/`; 188 files under `src/contracts/`.

## Reconciliation summary

- Source tool contracts extracted: **302**
- Contract source files contributing tools: **81**
- Historical advertised snapshots reconciled: **298**
- Snapshot-only tools: **0**
- Source-only tools: **4** — `audit_residual_unknowns`, `investigate_feature`, `prepare_bounded_process_capture`, `trace_crash`
- Every advertised snapshot name is covered by a current source contract.
- Tool contract names are deduplicated; helper functions, documentation examples and test fixtures are excluded.
- Machine-readable full records (schemas, source path, source excerpt SHA-256, permissions, effects, providers): `reports/mission28/rea_tool_inventory.json` and `registry/metadata/rea_tool_catalog.json`.

## Family distribution

| Family | Tools |
| --- | ---: |
| `official` | 41 |
| `native` | 40 |
| `adb` | 24 |
| `session` | 23 |
| `enhanced` | 13 |
| `application` | 12 |
| `managed` | 10 |
| `frida` | 9 |
| `javascript` | 9 |
| `browser` | 8 |
| `desktop-build` | 8 |
| `artifact` | 7 |
| `android` | 6 |
| `prompt` | 5 |
| `gdb` | 4 |
| `jeb` | 4 |
| `rizin-debug` | 4 |
| `evm` | 3 |
| `function-workflow` | 3 |
| `hopper-memory` | 3 |
| `uefi` | 3 |
| `web-script` | 3 |
| `analysis-settings` | 2 |
| `apktool` | 2 |
| `captures` | 2 |
| `cutter` | 2 |
| `firmware` | 2 |
| `flutter` | 2 |
| `jvm` | 2 |
| `pcap` | 2 |
| `python` | 2 |
| `reverse-engineering` | 2 |
| `signals` | 2 |
| `wasm` | 2 |
| `web-runtime` | 2 |
| `analysis-view` | 1 |
| `api` | 1 |
| `apkSignature` | 1 |
| `browser-scenario` | 1 |
| `cargo-manifest` | 1 |
| `catalog` | 1 |
| `deb` | 1 |
| `desktop-application` | 1 |
| `desktop-build-measure` | 1 |
| `desktop-build-secrets` | 1 |
| `environment` | 1 |
| `erlang` | 1 |
| `evtx-archive` | 1 |
| `go` | 1 |
| `gpu` | 1 |
| `guided-workflow-tool` | 1 |
| `il2cpp` | 1 |
| `java` | 1 |
| `labview` | 1 |
| `model` | 1 |
| `net-trace` | 1 |
| `ntfs-journal` | 1 |
| `nuget` | 1 |
| `oci` | 1 |
| `playwright-trace` | 1 |
| `release-exposure` | 1 |
| `rust` | 1 |
| `source-to-bundle-tool` | 1 |
| `sqlite` | 1 |
| `static-observed-endpoints-tool` | 1 |
| `v8` | 1 |
| `vsix` | 1 |
| `web-network-capture` | 1 |
| `yara` | 1 |

## Risk distribution (source contract effects)

| Risk | Tools |
| --- | ---: |
| read-only | 160 |
| elevated | 106 |
| critical | 36 |

## Provider registry snapshot

Availability is resolved at runtime by `engines.reverse_engineering.catalog.provider_inventory()`. `AVAILABLE_UNVERIFIED` means only an executable/version was found; compatibility and security tests have not passed. A missing provider is always `UNAVAILABLE`, never `VERIFIED`.

| Provider | Status | Reason |
| --- | --- | --- |
| `adb` | UNAVAILABLE | executable-not-found |
| `apksigner` | UNAVAILABLE | executable-not-found |
| `apktool` | UNAVAILABLE | executable-not-found |
| `binwalk` | UNAVAILABLE | executable-not-found |
| `cutter` | UNAVAILABLE | executable-not-found |
| `dotnet` | UNAVAILABLE | executable-not-found |
| `electron` | AVAILABLE_UNVERIFIED | ok |
| `evm` | UNAVAILABLE | executable-not-found |
| `frida` | UNAVAILABLE | executable-not-found |
| `gdb` | AVAILABLE_UNVERIFIED | ok |
| `ghidra` | UNAVAILABLE | executable-not-found |
| `go` | UNAVAILABLE | executable-not-found |
| `gpu` | UNAVAILABLE | executable-not-found |
| `hopper` | UNAVAILABLE | executable-not-found |
| `host-process` | BLOCKED | hardened-sandbox-backend-unavailable |
| `ida` | UNAVAILABLE | executable-not-found |
| `jadx` | UNAVAILABLE | executable-not-found |
| `jeb` | UNAVAILABLE | executable-not-found |
| `jvm` | AVAILABLE_UNVERIFIED | ok |
| `model` | AVAILABLE_UNVERIFIED | ok |
| `nexus-native` | VERIFIED | in-process-python-adapter |
| `objdump` | AVAILABLE_UNVERIFIED | ok |
| `pcap` | UNAVAILABLE | executable-not-found |
| `playwright` | AVAILABLE_UNVERIFIED | ok |
| `python` | AVAILABLE_UNVERIFIED | ok |
| `rizin` | UNAVAILABLE | executable-not-found |
| `rust` | UNAVAILABLE | executable-not-found |
| `signal` | AVAILABLE_UNVERIFIED | ok |
| `sqlite` | UNAVAILABLE | executable-not-found |
| `uefi` | UNAVAILABLE | executable-not-found |
| `wasm` | UNAVAILABLE | executable-not-found |
| `yara` | UNAVAILABLE | executable-not-found |

## Integration status rules

- **Global Registry (verified)**: NEXUS-native Python adapter implemented, self-tested and security-reviewed in Mission 28 tests; approved + verified + active + execution enabled.
- **Temporary Registry — Provider Unavailable**: one or more required provider executables are missing or blocked; non-public and non-executable.
- **Temporary Registry — Pending Verification**: provider is built-in or currently available-unverified, but the NEXUS adapter, functional compatibility and independent verification are not complete; non-public and non-executable.
- **Quarantine**: 0 tools; no catalog tool was found malicious, tampered, or license-violating.

## Complete tool table

| # | Original tool | Canonical NEXUS ID | Family | Providers | Risk | Required permissions | Effects (true) | Source contract | Integration status |
| ---: | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `act_on_build_computer` | `nexus.re.act_on_build_computer` | `desktop-build` | `host-process` | critical | `reverse_engineering:execute`, `tools:read` | mutatesSession, accessesNetwork, changesUiState, executesForeignCode | `src/contracts/desktopBuildToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 2 | `address_name` | `nexus.re.address_name` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 3 | `address_to_file_offset` | `nexus.re.address_to_file_offset` | `hopper-memory` | `hopper` | read-only | `tools:read` | none | `src/contracts/hopperMemoryContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (hopper) |
| 4 | `analyze_function` | `nexus.re.analyze_function` | `function-workflow` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/functionWorkflowToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 5 | `analyze_javascript_application` | `nexus.re.analyze_javascript_application` | `javascript` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/javascript/javascriptApplicationContract.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 6 | `analyze_swift_types` | `nexus.re.analyze_swift_types` | `enhanced` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/enhancedToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 7 | `analyze_web_bundle` | `nexus.re.analyze_web_bundle` | `browser` | `playwright` | elevated | `reverse_engineering:execute`, `tools:read` | writesFilesystem, launchesProcess | `src/contracts/browserToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 8 | `annotate_native_function` | `nexus.re.annotate_native_function` | `official` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, writesFilesystem, launchesProcess, mayDiscardData | `src/contracts/officialToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 9 | `audit_release_exposure` | `nexus.re.audit_release_exposure` | `release-exposure` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/releaseExposureToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 10 | `audit_residual_unknowns` | `nexus.re.audit_residual_unknowns` | `prompt` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/promptContracts.ts` | Temporary — PENDING_VERIFICATION |
| 11 | `batch_decompile` | `nexus.re.batch_decompile` | `enhanced` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/enhancedToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 12 | `binary_overview` | `nexus.re.binary_overview` | `enhanced` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/enhancedToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 13 | `binary_session` | `nexus.re.binary_session` | `session` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | launchesProcess | `src/contracts/sessionToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 14 | `build_call_path` | `nexus.re.build_call_path` | `session` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 15 | `build_reconstruction_obligation_ledger` | `nexus.re.build_reconstruction_obligation_ledger` | `application` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/applicationToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 16 | `capture_adb_screen` | `nexus.re.capture_adb_screen` | `adb` | `adb` | elevated | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 17 | `capture_browser_scenario` | `nexus.re.capture_browser_scenario` | `browser-scenario` | `playwright` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, writesFilesystem, launchesProcess, accessesNetwork, changesUiState, mayDiscardData, executesForeignCode | `src/contracts/browserScenarioToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 18 | `capture_electron_scenario` | `nexus.re.capture_electron_scenario` | `javascript` | `electron` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, writesFilesystem, launchesProcess, accessesNetwork, changesUiState, mayDiscardData, executesForeignCode | `src/contracts/javascript/electronToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 19 | `capture_native_ui_scenario` | `nexus.re.capture_native_ui_scenario` | `native` | `host-process` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, writesFilesystem, launchesProcess, accessesNetwork, changesUiState, mayDiscardData, executesForeignCode | `src/contracts/native/nativeToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 20 | `capture_process_scenario` | `nexus.re.capture_process_scenario` | `session` | `host-process` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess, accessesNetwork, executesForeignCode | `src/contracts/sessionToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 21 | `capture_web_screenshot` | `nexus.re.capture_web_screenshot` | `browser` | `playwright` | elevated | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | none | `src/contracts/browserToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 22 | `check_build_task` | `nexus.re.check_build_task` | `desktop-build` | `host-process` | critical | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess, accessesNetwork, executesForeignCode | `src/contracts/desktopBuildToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 23 | `close_binary` | `nexus.re.close_binary` | `session` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, accessesNetwork, mayDiscardData | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 24 | `close_build_computer` | `nexus.re.close_build_computer` | `desktop-build` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork, mayDiscardData | `src/contracts/desktopBuildToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 25 | `close_frida_session` | `nexus.re.close_frida_session` | `frida` | `ida`, `frida` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, launchesProcess, accessesNetwork, executesForeignCode | `src/contracts/fridaToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (ida, frida) |
| 26 | `close_gdb_session` | `nexus.re.close_gdb_session` | `gdb` | `gdb` | critical | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, launchesProcess, accessesNetwork, executesForeignCode | `src/contracts/gdbToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 27 | `close_rizin_debug_session` | `nexus.re.close_rizin_debug_session` | `rizin-debug` | `rizin` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, launchesProcess, accessesNetwork, executesForeignCode | `src/contracts/rizinDebugToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (rizin) |
| 28 | `cluster_artifacts` | `nexus.re.cluster_artifacts` | `session` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 29 | `collect_adb_bugreport` | `nexus.re.collect_adb_bugreport` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 30 | `comment` | `nexus.re.comment` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 31 | `compare_application_versions` | `nexus.re.compare_application_versions` | `application` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/applicationToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 32 | `compare_artifacts` | `nexus.re.compare_artifacts` | `session` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 33 | `compare_bundles` | `nexus.re.compare_bundles` | `session` | `nexus-native` | read-only | `tools:read` | mutatesSession | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 34 | `compare_functions` | `nexus.re.compare_functions` | `session` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 35 | `compare_javascript_export_shapes` | `nexus.re.compare_javascript_export_shapes` | `application` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/applicationToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 36 | `compare_managed_members` | `nexus.re.compare_managed_members` | `managed` | `dotnet` | read-only | `tools:read` | none | `src/contracts/managed/managedWorkflowToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (dotnet) |
| 37 | `compare_process_captures` | `nexus.re.compare_process_captures` | `session` | `nexus-native` | elevated | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | none | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 38 | `compare_source_to_bundle` | `nexus.re.compare_source_to_bundle` | `source-to-bundle-tool` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/sourceToBundleToolContract.ts` | Temporary — PENDING_VERIFICATION |
| 39 | `compare_static_and_observed_endpoints` | `nexus.re.compare_static_and_observed_endpoints` | `static-observed-endpoints-tool` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/staticObservedEndpointsToolContract.ts` | Temporary — PENDING_VERIFICATION |
| 40 | `compare_wasm_interfaces` | `nexus.re.compare_wasm_interfaces` | `wasm` | `wasm` | read-only | `tools:read` | none | `src/contracts/wasm/wasmComparisonContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (wasm) |
| 41 | `compare_web_captures` | `nexus.re.compare_web_captures` | `browser` | `playwright` | elevated | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | none | `src/contracts/browserToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 42 | `compare_web_screenshots` | `nexus.re.compare_web_screenshots` | `browser` | `playwright` | read-only | `tools:read` | none | `src/contracts/browserToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 43 | `correlate_static_and_runtime` | `nexus.re.correlate_static_and_runtime` | `session` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 44 | `current_address` | `nexus.re.current_address` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 45 | `current_document` | `nexus.re.current_document` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 46 | `current_procedure` | `nexus.re.current_procedure` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 47 | `cutter_command` | `nexus.re.cutter_command` | `cutter` | `cutter` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, writesFilesystem, launchesProcess, accessesNetwork, changesUiState, executesForeignCode | `src/contracts/cutterToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (cutter) |
| 48 | `decode_android_resources` | `nexus.re.decode_android_resources` | `apktool` | `apktool` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/apktool/apktoolToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (apktool) |
| 49 | `decode_interface_builder` | `nexus.re.decode_interface_builder` | `artifact` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/artifactToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 50 | `decode_signal_recording` | `nexus.re.decode_signal_recording` | `signals` | `signal` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/signals/signalToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 51 | `decompile_all` | `nexus.re.decompile_all` | `enhanced` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, changesUiState | `src/contracts/enhancedToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 52 | `decompile_jeb_item` | `nexus.re.decompile_jeb_item` | `jeb` | `jeb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, accessesNetwork | `src/contracts/jeb/jebToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (jeb) |
| 53 | `decompile_jvm_artifact` | `nexus.re.decompile_jvm_artifact` | `jvm` | `jvm` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/jvm/jvmToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 54 | `define_native_data_types` | `nexus.re.define_native_data_types` | `official` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, writesFilesystem, launchesProcess | `src/contracts/officialToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 55 | `demangle_swift` | `nexus.re.demangle_swift` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/nativeToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 56 | `derive_byte_signature` | `nexus.re.derive_byte_signature` | `official` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 57 | `discover_tools` | `nexus.re.discover_tools` | `catalog` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/catalog/catalogDiscovery.ts` | Temporary — PENDING_VERIFICATION |
| 58 | `discover_webmcp_tools` | `nexus.re.discover_webmcp_tools` | `browser` | `playwright` | read-only | `tools:read` | none | `src/contracts/browserToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 59 | `evaluate_reconstruction_coverage` | `nexus.re.evaluate_reconstruction_coverage` | `application` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/applicationToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 60 | `execute_rizin_command` | `nexus.re.execute_rizin_command` | `reverse-engineering` | `rizin` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, writesFilesystem, launchesProcess, accessesNetwork, mayDiscardData, executesForeignCode | `src/contracts/reverseEngineeringToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (rizin) |
| 61 | `export_build_environment` | `nexus.re.export_build_environment` | `desktop-build` | `host-process` | critical | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess, accessesNetwork, executesForeignCode | `src/contracts/desktopBuildToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 62 | `export_environment_bundle` | `nexus.re.export_environment_bundle` | `environment` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | writesFilesystem | `src/contracts/environmentToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 63 | `export_evidence_bundle` | `nexus.re.export_evidence_bundle` | `session` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | writesFilesystem, mayDiscardData | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 64 | `export_web_scripts` | `nexus.re.export_web_scripts` | `web-script` | `playwright` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem | `src/contracts/webScriptToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 65 | `extract_artifact` | `nexus.re.extract_artifact` | `artifact` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/artifactToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 66 | `extract_firmware` | `nexus.re.extract_firmware` | `firmware` | `binwalk` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/firmware/firmwareToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (binwalk) |
| 67 | `extract_uefi_firmware` | `nexus.re.extract_uefi_firmware` | `uefi` | `binwalk`, `uefi` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/uefi/uefiToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (binwalk, uefi) |
| 68 | `find_changed_behavior` | `nexus.re.find_changed_behavior` | `session` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 69 | `find_xrefs_to_name` | `nexus.re.find_xrefs_to_name` | `enhanced` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/enhancedToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 70 | `frida_session_status` | `nexus.re.frida_session_status` | `frida` | `ida`, `frida` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | none | `src/contracts/fridaToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (ida, frida) |
| 71 | `gdb_console` | `nexus.re.gdb_console` | `gdb` | `gdb` | critical | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, writesFilesystem, launchesProcess, accessesNetwork, executesForeignCode | `src/contracts/gdbToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 72 | `gdb_session_status` | `nexus.re.gdb_session_status` | `gdb` | `gdb` | critical | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/gdbToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 73 | `get_call_graph` | `nexus.re.get_call_graph` | `enhanced` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/enhancedToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 74 | `get_evidence_bundle` | `nexus.re.get_evidence_bundle` | `session` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 75 | `get_navigation_context` | `nexus.re.get_navigation_context` | `session` | `nexus-native` | read-only | `tools:read` | mutatesSession | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 76 | `get_objc_classes` | `nexus.re.get_objc_classes` | `enhanced` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/enhancedToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 77 | `get_objc_protocols` | `nexus.re.get_objc_protocols` | `enhanced` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/enhancedToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 78 | `goto_address` | `nexus.re.goto_address` | `official` | `nexus-native` | read-only | `tools:read` | mutatesSession, changesUiState | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 79 | `guided_workflows` | `nexus.re.guided_workflows` | `guided-workflow-tool` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/guidedWorkflowToolContract.ts` | Temporary — PENDING_VERIFICATION |
| 80 | `identify_flutter_build` | `nexus.re.identify_flutter_build` | `flutter` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem | `src/contracts/flutter/flutterToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 81 | `identify_native_toolchain` | `nexus.re.identify_native_toolchain` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 82 | `import_evidence_bundle` | `nexus.re.import_evidence_bundle` | `session` | `nexus-native` | read-only | `tools:read` | mutatesSession | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 83 | `import_managed_reconstruction` | `nexus.re.import_managed_reconstruction` | `managed` | `dotnet` | read-only | `tools:read` | none | `src/contracts/managed/managedWorkflowToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (dotnet) |
| 84 | `inline_comment` | `nexus.re.inline_comment` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 85 | `inspect_adb_client` | `nexus.re.inspect_adb_client` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 86 | `inspect_adb_device` | `nexus.re.inspect_adb_device` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 87 | `inspect_adb_display` | `nexus.re.inspect_adb_display` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 88 | `inspect_adb_package` | `nexus.re.inspect_adb_package` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 89 | `inspect_adb_window` | `nexus.re.inspect_adb_window` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 90 | `inspect_address_context` | `nexus.re.inspect_address_context` | `session` | `nexus-native` | read-only | `tools:read` | mutatesSession | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 91 | `inspect_analysis_settings` | `nexus.re.inspect_analysis_settings` | `analysis-settings` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/analysisSettingsContracts.ts` | Temporary — PENDING_VERIFICATION |
| 92 | `inspect_analysis_view` | `nexus.re.inspect_analysis_view` | `analysis-view` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/analysisViewToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 93 | `inspect_android_class` | `nexus.re.inspect_android_class` | `android` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/android/androidToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 94 | `inspect_android_jni_bindings` | `nexus.re.inspect_android_jni_bindings` | `android` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/android/androidToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 95 | `inspect_android_method` | `nexus.re.inspect_android_method` | `android` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/android/androidToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 96 | `inspect_android_package` | `nexus.re.inspect_android_package` | `android` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/android/androidToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 97 | `inspect_api_contract` | `nexus.re.inspect_api_contract` | `api` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/apiContractToolContracts.ts` | Global — VERIFIED |
| 98 | `inspect_apk_signature` | `nexus.re.inspect_apk_signature` | `apkSignature` | `apksigner` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/apkSignature/apkSignatureToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (apksigner) |
| 99 | `inspect_apktool_client` | `nexus.re.inspect_apktool_client` | `apktool` | `apktool` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess | `src/contracts/apktool/apktoolToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (apktool) |
| 100 | `inspect_apple_ips` | `nexus.re.inspect_apple_ips` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 101 | `inspect_artifact` | `nexus.re.inspect_artifact` | `artifact` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/artifactToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 102 | `inspect_asset_catalog` | `nexus.re.inspect_asset_catalog` | `artifact` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/artifactToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 103 | `inspect_baml` | `nexus.re.inspect_baml` | `managed` | `dotnet` | read-only | `tools:read` | none | `src/contracts/managed/bamlToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (dotnet) |
| 104 | `inspect_binary_hardening` | `nexus.re.inspect_binary_hardening` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Global — VERIFIED |
| 105 | `inspect_binary_layout` | `nexus.re.inspect_binary_layout` | `native` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Global — VERIFIED |
| 106 | `inspect_byte_entropy` | `nexus.re.inspect_byte_entropy` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Global — VERIFIED |
| 107 | `inspect_cargo_manifest` | `nexus.re.inspect_cargo_manifest` | `cargo-manifest` | `go` | read-only | `tools:read` | none | `src/contracts/cargoManifestToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (go) |
| 108 | `inspect_dart_aot` | `nexus.re.inspect_dart_aot` | `flutter` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem | `src/contracts/flutter/flutterToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 109 | `inspect_deb_package` | `nexus.re.inspect_deb_package` | `deb` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/deb/debPackageToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 110 | `inspect_desktop_application` | `nexus.re.inspect_desktop_application` | `desktop-application` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/desktopApplicationToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 111 | `inspect_devicetree` | `nexus.re.inspect_devicetree` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 112 | `inspect_dwarf_units` | `nexus.re.inspect_dwarf_units` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 113 | `inspect_electron_fuses` | `nexus.re.inspect_electron_fuses` | `javascript` | `electron` | read-only | `tools:read` | none | `src/contracts/javascript/electronToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 114 | `inspect_electron_page` | `nexus.re.inspect_electron_page` | `javascript` | `electron` | read-only | `tools:read` | none | `src/contracts/javascript/electronToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 115 | `inspect_elf_debug_link` | `nexus.re.inspect_elf_debug_link` | `native` | `nexus-native` | elevated | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 116 | `inspect_elf_dependencies` | `nexus.re.inspect_elf_dependencies` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 117 | `inspect_elf_notes` | `nexus.re.inspect_elf_notes` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 118 | `inspect_elf_unwind_ranges` | `nexus.re.inspect_elf_unwind_ranges` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 119 | `inspect_erlang_beam` | `nexus.re.inspect_erlang_beam` | `erlang` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/erlang/beamToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 120 | `inspect_esp_nvs` | `nexus.re.inspect_esp_nvs` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 121 | `inspect_evm_interface` | `nexus.re.inspect_evm_interface` | `evm` | `evm` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/evm/evmToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (evm) |
| 122 | `inspect_evtx_archive` | `nexus.re.inspect_evtx_archive` | `evtx-archive` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/evtxArchiveToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 123 | `inspect_file_strings` | `nexus.re.inspect_file_strings` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 124 | `inspect_firmware_architecture_candidates` | `nexus.re.inspect_firmware_architecture_candidates` | `native` | `ida`, `binwalk` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (ida, binwalk) |
| 125 | `inspect_firmware_mmio` | `nexus.re.inspect_firmware_mmio` | `native` | `binwalk` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (binwalk) |
| 126 | `inspect_firmware_regions` | `nexus.re.inspect_firmware_regions` | `firmware` | `binwalk` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/firmware/firmwareToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (binwalk) |
| 127 | `inspect_firmware_vector_table` | `nexus.re.inspect_firmware_vector_table` | `native` | `binwalk` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (binwalk) |
| 128 | `inspect_go_binary` | `nexus.re.inspect_go_binary` | `go` | `go` | read-only | `tools:read` | none | `src/contracts/go/goToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (go) |
| 129 | `inspect_gpu_code_objects` | `nexus.re.inspect_gpu_code_objects` | `gpu` | `gpu` | read-only | `tools:read` | none | `src/contracts/gpu/gpuToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (gpu) |
| 130 | `inspect_il2cpp_metadata` | `nexus.re.inspect_il2cpp_metadata` | `il2cpp` | `dotnet` | read-only | `tools:read` | none | `src/contracts/il2cpp/il2cppToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (dotnet) |
| 131 | `inspect_jeb_client` | `nexus.re.inspect_jeb_client` | `jeb` | `jeb` | read-only | `tools:read` | mutatesSession, accessesNetwork | `src/contracts/jeb/jebToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (jeb) |
| 132 | `inspect_jvm_decompiler` | `nexus.re.inspect_jvm_decompiler` | `jvm` | `jvm` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess | `src/contracts/jvm/jvmToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 133 | `inspect_jvm_members` | `nexus.re.inspect_jvm_members` | `artifact` | `jvm` | read-only | `tools:read` | none | `src/contracts/artifactToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 134 | `inspect_kernel_build_config` | `nexus.re.inspect_kernel_build_config` | `native` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 135 | `inspect_kernel_module` | `nexus.re.inspect_kernel_module` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 136 | `inspect_keyed_archive` | `nexus.re.inspect_keyed_archive` | `artifact` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/artifactToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 137 | `inspect_labview_artifact` | `nexus.re.inspect_labview_artifact` | `labview` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/labview/labviewToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 138 | `inspect_macho` | `nexus.re.inspect_macho` | `native` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | writesFilesystem | `src/contracts/native/nativeToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 139 | `inspect_macho_function_starts` | `nexus.re.inspect_macho_function_starts` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 140 | `inspect_managed_artifact` | `nexus.re.inspect_managed_artifact` | `managed` | `dotnet` | read-only | `tools:read` | none | `src/contracts/managed/managedToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (dotnet) |
| 141 | `inspect_managed_members` | `nexus.re.inspect_managed_members` | `managed` | `dotnet` | read-only | `tools:read` | none | `src/contracts/managed/managedToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (dotnet) |
| 142 | `inspect_managed_native_boundaries` | `nexus.re.inspect_managed_native_boundaries` | `managed` | `dotnet` | read-only | `tools:read` | none | `src/contracts/managed/managedToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (dotnet) |
| 143 | `inspect_maven_gradle_metadata` | `nexus.re.inspect_maven_gradle_metadata` | `java` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/java/mavenGradleMetadataToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 144 | `inspect_model_artifact` | `nexus.re.inspect_model_artifact` | `model` | `model` | read-only | `tools:read` | none | `src/contracts/model/modelToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 145 | `inspect_native_api` | `nexus.re.inspect_native_api` | `function-workflow` | `nexus-native` | read-only | `tools:read` | mutatesSession, changesUiState | `src/contracts/functionWorkflowToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 146 | `inspect_native_data_type` | `nexus.re.inspect_native_data_type` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 147 | `inspect_native_dispatch_metadata` | `nexus.re.inspect_native_dispatch_metadata` | `enhanced` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/enhancedToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 148 | `inspect_native_exports` | `nexus.re.inspect_native_exports` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 149 | `inspect_native_initializers` | `nexus.re.inspect_native_initializers` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 150 | `inspect_native_instruction` | `nexus.re.inspect_native_instruction` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 151 | `inspect_native_load_image` | `nexus.re.inspect_native_load_image` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 152 | `inspect_nettrace` | `nexus.re.inspect_nettrace` | `net-trace` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/netTraceToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 153 | `inspect_ntfs_journal` | `nexus.re.inspect_ntfs_journal` | `ntfs-journal` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/ntfsJournalToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 154 | `inspect_nuget_nupkg` | `nexus.re.inspect_nuget_nupkg` | `nuget` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/nuget/nupkgToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 155 | `inspect_oci_image_layout` | `nexus.re.inspect_oci_image_layout` | `oci` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/oci/ociImageLayoutToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 156 | `inspect_packet_capture` | `nexus.re.inspect_packet_capture` | `captures` | `host-process` | elevated | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/captures/captureToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 157 | `inspect_packet_fields` | `nexus.re.inspect_packet_fields` | `captures` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/captures/captureToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 158 | `inspect_pcap_capture` | `nexus.re.inspect_pcap_capture` | `pcap` | `pcap` | elevated | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/pcap/pcapToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (pcap) |
| 159 | `inspect_pcap_client` | `nexus.re.inspect_pcap_client` | `pcap` | `pcap` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/pcap/pcapToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (pcap) |
| 160 | `inspect_pe_certificates` | `nexus.re.inspect_pe_certificates` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 161 | `inspect_pe_imports` | `nexus.re.inspect_pe_imports` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 162 | `inspect_pe_load_config` | `nexus.re.inspect_pe_load_config` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 163 | `inspect_pe_overlay` | `nexus.re.inspect_pe_overlay` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 164 | `inspect_pe_resources` | `nexus.re.inspect_pe_resources` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 165 | `inspect_pe_unwind_ranges` | `nexus.re.inspect_pe_unwind_ranges` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 166 | `inspect_playwright_trace` | `nexus.re.inspect_playwright_trace` | `playwright-trace` | `playwright` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/playwrightTraceToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 167 | `inspect_plist` | `nexus.re.inspect_plist` | `native` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | writesFilesystem | `src/contracts/native/nativeToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 168 | `inspect_procedure_hardware_instructions` | `nexus.re.inspect_procedure_hardware_instructions` | `function-workflow` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/functionWorkflowToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 169 | `inspect_python_pyc` | `nexus.re.inspect_python_pyc` | `python` | `python` | read-only | `tools:read` | none | `src/contracts/python/pythonPycToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 170 | `inspect_python_wheel` | `nexus.re.inspect_python_wheel` | `python` | `python` | read-only | `tools:read` | none | `src/contracts/python/pythonWheelToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 171 | `inspect_recorded_crash` | `nexus.re.inspect_recorded_crash` | `native` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 172 | `inspect_rust_binary` | `nexus.re.inspect_rust_binary` | `rust` | `rust` | read-only | `tools:read` | none | `src/contracts/rust/rustToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (rust) |
| 173 | `inspect_signal_decoders` | `nexus.re.inspect_signal_decoders` | `signals` | `signal` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/signals/signalToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 174 | `inspect_signature` | `nexus.re.inspect_signature` | `native` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | writesFilesystem | `src/contracts/native/nativeToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 175 | `inspect_sqlite_database` | `nexus.re.inspect_sqlite_database` | `sqlite` | `sqlite` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/sqlite/sqliteToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (sqlite) |
| 176 | `inspect_uefi_firmware` | `nexus.re.inspect_uefi_firmware` | `uefi` | `binwalk`, `uefi` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/uefi/uefiToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (binwalk, uefi) |
| 177 | `inspect_uefi_nvram` | `nexus.re.inspect_uefi_nvram` | `uefi` | `uefi` | read-only | `tools:read` | none | `src/contracts/uefi/uefiToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (uefi) |
| 178 | `inspect_uniffi_library` | `nexus.re.inspect_uniffi_library` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 179 | `inspect_v8_code_cache` | `nexus.re.inspect_v8_code_cache` | `v8` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/v8/v8CodeCacheToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 180 | `inspect_vsix_package` | `nexus.re.inspect_vsix_package` | `vsix` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/vsix/vsixPackageToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 181 | `inspect_wasm_artifact` | `nexus.re.inspect_wasm_artifact` | `wasm` | `wasm` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/wasm/wasmToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (wasm) |
| 182 | `inspect_web_event_listeners` | `nexus.re.inspect_web_event_listeners` | `web-runtime` | `playwright` | read-only | `tools:read` | none | `src/contracts/webRuntimeToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 183 | `inspect_web_network_capture` | `nexus.re.inspect_web_network_capture` | `web-network-capture` | `playwright` | elevated | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/webNetworkCaptureToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 184 | `inspect_web_page` | `nexus.re.inspect_web_page` | `browser` | `playwright` | read-only | `tools:read` | none | `src/contracts/browserToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 185 | `inspect_windows_minidump` | `nexus.re.inspect_windows_minidump` | `native` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 186 | `inspect_windows_shortcut` | `nexus.re.inspect_windows_shortcut` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/binaryDiagnosticsToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 187 | `inspect_with_objdump` | `nexus.re.inspect_with_objdump` | `reverse-engineering` | `objdump` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess | `src/contracts/reverseEngineeringToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 188 | `inspect_yara_matches` | `nexus.re.inspect_yara_matches` | `yara` | `yara` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/yara/yaraToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (yara) |
| 189 | `install_adb_package` | `nexus.re.install_adb_package` | `adb` | `adb` | critical | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, launchesProcess, accessesNetwork, mutatesDevice | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 190 | `instrument_with_frida` | `nexus.re.instrument_with_frida` | `frida` | `ida`, `frida` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, launchesProcess, accessesNetwork, executesForeignCode | `src/contracts/fridaToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (ida, frida) |
| 191 | `inventory_managed_features` | `nexus.re.inventory_managed_features` | `managed` | `dotnet` | read-only | `tools:read` | none | `src/contracts/managed/managedFeatureInventoryToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (dotnet) |
| 192 | `investigate_feature` | `nexus.re.investigate_feature` | `prompt` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/promptContracts.ts` | Temporary — PENDING_VERIFICATION |
| 193 | `list_adb_devices` | `nexus.re.list_adb_devices` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 194 | `list_adb_directory` | `nexus.re.list_adb_directory` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 195 | `list_adb_features` | `nexus.re.list_adb_features` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 196 | `list_adb_packages` | `nexus.re.list_adb_packages` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 197 | `list_adb_processes` | `nexus.re.list_adb_processes` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 198 | `list_adb_services` | `nexus.re.list_adb_services` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 199 | `list_architectures` | `nexus.re.list_architectures` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/nativeToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 200 | `list_bookmarks` | `nexus.re.list_bookmarks` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 201 | `list_browser_targets` | `nexus.re.list_browser_targets` | `browser` | `playwright` | read-only | `tools:read` | none | `src/contracts/browserToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 202 | `list_cutter_sessions` | `nexus.re.list_cutter_sessions` | `cutter` | `cutter` | read-only | `tools:read` | accessesNetwork | `src/contracts/cutterToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (cutter) |
| 203 | `list_documents` | `nexus.re.list_documents` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 204 | `list_electron_targets` | `nexus.re.list_electron_targets` | `javascript` | `electron` | read-only | `tools:read` | none | `src/contracts/javascript/electronToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 205 | `list_frida_devices` | `nexus.re.list_frida_devices` | `frida` | `ida`, `frida` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | launchesProcess, accessesNetwork | `src/contracts/fridaToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (ida, frida) |
| 206 | `list_frida_processes` | `nexus.re.list_frida_processes` | `frida` | `ida`, `frida` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | launchesProcess, accessesNetwork | `src/contracts/fridaToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (ida, frida) |
| 207 | `list_javascript_runtime_targets` | `nexus.re.list_javascript_runtime_targets` | `javascript` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/javascript/javascriptRuntimeObservationToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 208 | `list_jeb_units` | `nexus.re.list_jeb_units` | `jeb` | `jeb` | read-only | `tools:read` | mutatesSession, accessesNetwork | `src/contracts/jeb/jebToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (jeb) |
| 209 | `list_names` | `nexus.re.list_names` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 210 | `list_procedures` | `nexus.re.list_procedures` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 211 | `list_segments` | `nexus.re.list_segments` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 212 | `list_strings` | `nexus.re.list_strings` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Global — VERIFIED |
| 213 | `list_unknowns` | `nexus.re.list_unknowns` | `session` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 214 | `load_frida_script` | `nexus.re.load_frida_script` | `frida` | `ida`, `frida` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, launchesProcess, accessesNetwork, executesForeignCode | `src/contracts/fridaToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (ida, frida) |
| 215 | `map_solidity_source` | `nexus.re.map_solidity_source` | `evm` | `evm` | read-only | `tools:read` | none | `src/contracts/evm/solidityMetadataToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (evm) |
| 216 | `mark_build_checkpoint` | `nexus.re.mark_build_checkpoint` | `desktop-build` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, accessesNetwork | `src/contracts/desktopBuildToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 217 | `match_native_functions` | `nexus.re.match_native_functions` | `session` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 218 | `measure_build_task` | `nexus.re.measure_build_task` | `desktop-build-measure` | `host-process` | critical | `reverse_engineering:execute`, `tools:read` | writesFilesystem, launchesProcess, accessesNetwork, changesUiState, executesForeignCode | `src/contracts/desktopBuildMeasureContract.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 219 | `next_address` | `nexus.re.next_address` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 220 | `observe_javascript_runtime` | `nexus.re.observe_javascript_runtime` | `javascript` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/javascript/javascriptRuntimeObservationToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 221 | `observe_native_calls` | `nexus.re.observe_native_calls` | `native` | `host-process` | critical | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess, accessesNetwork, changesUiState, executesForeignCode | `src/contracts/native/nativeToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 222 | `observe_native_ui` | `nexus.re.observe_native_ui` | `native` | `host-process` | critical | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, writesFilesystem, launchesProcess, accessesNetwork, changesUiState, mayDiscardData, executesForeignCode | `src/contracts/native/nativeToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 223 | `observe_web_execution` | `nexus.re.observe_web_execution` | `web-runtime` | `playwright` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, accessesNetwork, mayDiscardData | `src/contracts/webRuntimeToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 224 | `observe_web_session` | `nexus.re.observe_web_session` | `browser` | `playwright` | read-only | `tools:read` | none | `src/contracts/browserToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 225 | `open_binary` | `nexus.re.open_binary` | `application` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess, accessesNetwork, mayDiscardData | `src/contracts/openBinaryToolContract.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 226 | `open_bundle_resources` | `nexus.re.open_bundle_resources` | `session` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, accessesNetwork, mayDiscardData | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 227 | `open_jeb_project` | `nexus.re.open_jeb_project` | `jeb` | `jeb` | read-only | `tools:read` | mutatesSession, accessesNetwork | `src/contracts/jeb/jebToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (jeb) |
| 228 | `prepare_bounded_process_capture` | `nexus.re.prepare_bounded_process_capture` | `prompt` | `nexus-native` | elevated | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | none | `src/contracts/promptContracts.ts` | Temporary — PENDING_VERIFICATION |
| 229 | `prev_address` | `nexus.re.prev_address` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 230 | `procedure_address` | `nexus.re.procedure_address` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 231 | `procedure_assembly` | `nexus.re.procedure_assembly` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 232 | `procedure_callees` | `nexus.re.procedure_callees` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 233 | `procedure_callers` | `nexus.re.procedure_callers` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 234 | `procedure_info` | `nexus.re.procedure_info` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 235 | `procedure_pseudo_code` | `nexus.re.procedure_pseudo_code` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 236 | `procedure_references` | `nexus.re.procedure_references` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 237 | `project_android_application_graph` | `nexus.re.project_android_application_graph` | `application` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/applicationToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 238 | `project_apple_application_graph` | `nexus.re.project_apple_application_graph` | `application` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/applicationToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 239 | `project_harmony_application_graph` | `nexus.re.project_harmony_application_graph` | `application` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/applicationToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 240 | `project_managed_application_graph` | `nexus.re.project_managed_application_graph` | `managed` | `dotnet` | read-only | `tools:read` | none | `src/contracts/managed/managedWorkflowToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (dotnet) |
| 241 | `pull_adb_file` | `nexus.re.pull_adb_file` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 242 | `pull_adb_package` | `nexus.re.pull_adb_package` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 243 | `push_adb_file` | `nexus.re.push_adb_file` | `adb` | `adb` | critical | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, writesFilesystem, launchesProcess, accessesNetwork, mutatesDevice | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 244 | `read_adb_logcat` | `nexus.re.read_adb_logcat` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 245 | `read_adb_setting` | `nexus.re.read_adb_setting` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 246 | `read_bytes` | `nexus.re.read_bytes` | `hopper-memory` | `hopper` | read-only | `tools:read` | none | `src/contracts/hopperMemoryContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (hopper) |
| 247 | `read_function_instructions` | `nexus.re.read_function_instructions` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 248 | `read_guidance_section` | `nexus.re.read_guidance_section` | `application` | `ida` | read-only | `tools:read` | none | `src/contracts/applicationToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (ida) |
| 249 | `reconcile_javascript_runtime` | `nexus.re.reconcile_javascript_runtime` | `javascript` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/javascript/electronToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 250 | `record_build_consent` | `nexus.re.record_build_consent` | `desktop-build-secrets` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession | `src/contracts/desktopBuildSecretsContract.ts` | Temporary — PENDING_VERIFICATION |
| 251 | `record_unknown` | `nexus.re.record_unknown` | `session` | `nexus-native` | read-only | `tools:read` | mutatesSession | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 252 | `recover_javascript_sources` | `nexus.re.recover_javascript_sources` | `javascript` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/javascript/javascriptRecoveryToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 253 | `recover_protobuf_descriptors` | `nexus.re.recover_protobuf_descriptors` | `managed` | `dotnet` | read-only | `tools:read` | none | `src/contracts/managed/protobufDescriptorToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (dotnet) |
| 254 | `reset_investigation` | `nexus.re.reset_investigation` | `session` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, accessesNetwork, mayDiscardData | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 255 | `resolve_adb_packages` | `nexus.re.resolve_adb_packages` | `adb` | `adb` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 256 | `resolve_containing_procedure` | `nexus.re.resolve_containing_procedure` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 257 | `resolve_native_call_targets` | `nexus.re.resolve_native_call_targets` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 258 | `resume_frida_session` | `nexus.re.resume_frida_session` | `frida` | `ida`, `frida` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, launchesProcess, accessesNetwork, executesForeignCode | `src/contracts/fridaToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (ida, frida) |
| 259 | `rizin_debug_command` | `nexus.re.rizin_debug_command` | `rizin-debug` | `rizin` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, writesFilesystem, launchesProcess, accessesNetwork, changesUiState, mayDiscardData, executesForeignCode | `src/contracts/rizinDebugToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (rizin) |
| 260 | `rizin_debug_session_status` | `nexus.re.rizin_debug_session_status` | `rizin-debug` | `rizin` | elevated | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesSession | `src/contracts/rizinDebugToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (rizin) |
| 261 | `sample_windows_process` | `nexus.re.sample_windows_process` | `native` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/native/nativeToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 262 | `search_android_classes` | `nexus.re.search_android_classes` | `android` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/android/androidToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 263 | `search_bytes` | `nexus.re.search_bytes` | `hopper-memory` | `hopper` | read-only | `tools:read` | none | `src/contracts/hopperMemoryContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (hopper) |
| 264 | `search_guidance` | `nexus.re.search_guidance` | `application` | `ida` | read-only | `tools:read` | none | `src/contracts/applicationToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (ida) |
| 265 | `search_instructions` | `nexus.re.search_instructions` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 266 | `search_procedures` | `nexus.re.search_procedures` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 267 | `search_strings` | `nexus.re.search_strings` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Global — VERIFIED |
| 268 | `set_address_name` | `nexus.re.set_address_name` | `official` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, mayDiscardData | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 269 | `set_addresses_names` | `nexus.re.set_addresses_names` | `official` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, mayDiscardData | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 270 | `set_bookmark` | `nexus.re.set_bookmark` | `official` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, mayDiscardData | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 271 | `set_comment` | `nexus.re.set_comment` | `official` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, mayDiscardData | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 272 | `set_inline_comment` | `nexus.re.set_inline_comment` | `official` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, mayDiscardData | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 273 | `start_adb_activity` | `nexus.re.start_adb_activity` | `adb` | `adb` | critical | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, launchesProcess, accessesNetwork, mutatesDevice | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 274 | `start_adb_app` | `nexus.re.start_adb_app` | `adb` | `adb` | critical | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, launchesProcess, accessesNetwork, mutatesDevice | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 275 | `start_build_capture` | `nexus.re.start_build_capture` | `desktop-build` | `host-process` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork, changesUiState, executesForeignCode | `src/contracts/desktopBuildToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 276 | `start_build_computer` | `nexus.re.start_build_computer` | `desktop-build` | `host-process` | critical | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess, accessesNetwork, executesForeignCode | `src/contracts/desktopBuildToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 277 | `start_frida_session` | `nexus.re.start_frida_session` | `frida` | `ida`, `frida` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, launchesProcess, accessesNetwork | `src/contracts/fridaToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (ida, frida) |
| 278 | `start_gdb_session` | `nexus.re.start_gdb_session` | `gdb` | `gdb` | critical | `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess | `src/contracts/gdbToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 279 | `start_rizin_debug_session` | `nexus.re.start_rizin_debug_session` | `rizin-debug` | `rizin` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, launchesProcess, accessesNetwork, executesForeignCode | `src/contracts/rizinDebugToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (rizin) |
| 280 | `stop_adb_app` | `nexus.re.stop_adb_app` | `adb` | `adb` | critical | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, launchesProcess, accessesNetwork, mutatesDevice | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 281 | `stop_build_capture` | `nexus.re.stop_build_capture` | `desktop-build` | `host-process` | elevated | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesSession, launchesProcess, accessesNetwork, changesUiState | `src/contracts/desktopBuildToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 282 | `trace_android_references` | `nexus.re.trace_android_references` | `android` | `host-process` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/android/androidToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (host-process) |
| 283 | `trace_application_feature` | `nexus.re.trace_application_feature` | `application` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/applicationToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 284 | `trace_call_path` | `nexus.re.trace_call_path` | `enhanced` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession | `src/contracts/enhancedToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 285 | `trace_crash` | `nexus.re.trace_crash` | `prompt` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/promptContracts.ts` | Temporary — PENDING_VERIFICATION |
| 286 | `trace_dylib_resolution` | `nexus.re.trace_dylib_resolution` | `artifact` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/artifactToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 287 | `trace_feature` | `nexus.re.trace_feature` | `enhanced` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession | `src/contracts/enhancedToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 288 | `trace_javascript_semantics` | `nexus.re.trace_javascript_semantics` | `application` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/applicationToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 289 | `trace_native_ui_action` | `nexus.re.trace_native_ui_action` | `enhanced` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/enhancedToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 290 | `trace_native_values` | `nexus.re.trace_native_values` | `enhanced` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | none | `src/contracts/enhancedToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 291 | `trace_web_module_imports` | `nexus.re.trace_web_module_imports` | `web-script` | `playwright` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess, accessesNetwork | `src/contracts/webScriptToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 292 | `trace_web_source_location` | `nexus.re.trace_web_source_location` | `web-script` | `playwright` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesSession, writesFilesystem, launchesProcess | `src/contracts/webScriptToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 293 | `uninstall_adb_package` | `nexus.re.uninstall_adb_package` | `adb` | `adb` | critical | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, launchesProcess, accessesNetwork, mutatesDevice | `src/contracts/adb/adbToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (adb) |
| 294 | `unload_frida_script` | `nexus.re.unload_frida_script` | `frida` | `ida`, `frida` | critical | `reverse_engineering:analyze`, `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, launchesProcess, accessesNetwork | `src/contracts/fridaToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (ida, frida) |
| 295 | `unset_bookmark` | `nexus.re.unset_bookmark` | `official` | `nexus-native` | elevated | `reverse_engineering:execute`, `tools:read` | mutatesTarget, mutatesSession, mayDiscardData | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 296 | `update_analysis_settings` | `nexus.re.update_analysis_settings` | `analysis-settings` | `nexus-native` | read-only | `tools:read` | mutatesSession | `src/contracts/analysisSettingsContracts.ts` | Temporary — PENDING_VERIFICATION |
| 297 | `update_unknown` | `nexus.re.update_unknown` | `session` | `nexus-native` | read-only | `tools:read` | mutatesSession | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 298 | `verify_managed_native_boundaries` | `nexus.re.verify_managed_native_boundaries` | `managed` | `dotnet` | read-only | `tools:read` | none | `src/contracts/managed/managedWorkflowToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (dotnet) |
| 299 | `verify_reconstruction` | `nexus.re.verify_reconstruction` | `prompt` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/promptContracts.ts` | Temporary — PENDING_VERIFICATION |
| 300 | `verify_solidity_metadata` | `nexus.re.verify_solidity_metadata` | `evm` | `evm` | read-only | `tools:read` | none | `src/contracts/evm/solidityMetadataToolContracts.ts` | Temporary — PROVIDER_UNAVAILABLE (evm) |
| 301 | `verify_unknown_resolution` | `nexus.re.verify_unknown_resolution` | `session` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/sessionToolContracts.ts` | Temporary — PENDING_VERIFICATION |
| 302 | `xrefs` | `nexus.re.xrefs` | `official` | `nexus-native` | read-only | `tools:read` | none | `src/contracts/officialToolContracts.ts` | Temporary — PENDING_VERIFICATION |

## Minimum capability checklist coverage (catalog evidence)

| Area | Catalog families / tools present |
| --- | --- |
| Native binary analysis | Ghidra, IDA, Hopper, Binary Ninja, Cutter, Rizin, objdump, disassembly, decompilation, functions, symbols, imports/exports, xrefs, layout, ELF/PE/Mach-O |
| Debugging/runtime | GDB, Rizin debugger, Frida, process observation, memory inspection, tracing, dynamic instrumentation, crash analysis |
| Android/mobile | JADX, Apktool, ADB, APK signatures, manifest analysis, native libraries, application graph, Flutter analysis |
| JavaScript/Electron/Web | JavaScript apps, Electron, bundles/source maps, CDP/browser, Playwright, HAR/network capture, API surface, module graphs, runtime reconciliation |
| Managed/VM formats | .NET, JVM/Java, JEB, BAML, protobuf descriptors, NuGet, VSIX, Python bytecode/wheels, Erlang BEAM, V8 cache |
| Firmware/specialized | UEFI, firmware, WASM, EVM, GPU artifacts, Rust/Go, SQLite, PCAP, YARA, OCI layouts, archives, embedded formats |

The catalog is the authoritative list. Presence in the catalog does not mean the provider is installed or the tool is verified. `catalog.py` defines provider adapters for the 32 referenced provider names; external providers remain unverified until real-provider tests pass.

