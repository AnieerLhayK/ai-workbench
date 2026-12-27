# Registered external tools (non-asset boundary)

`ai-workbench` supports two distinct application categories:

1. **Workbench-owned applications**: Source, tests, assets and portable docs live inside this package (`muti-ai`, `e-Diary`, `Personal Experiment Box`, `e-Chatter`, `CI Repair`).
2. **Registered external tools**: Independent external repositories catalogued by `ai-workbench` for discovery and optional local launch, without becoming workbench-owned source assets.

## Boundary rules

- **Catalogued, not owned**: An external tool keeps its own Git repository, runtime dependencies, tests, upstream attribution and license terms. Never copy an external tool's source tree into `packages/ai-workbench/` or add its source files to `projection-contract.json`.
- **Two-layer contract**:
  - `src/ai_workbench/external_tools.json` holds only portable metadata (`id`, `display_name`, `boundary: "external_tool"`, `ownership: "external_not_asset"`, `launch_kind`, `config_key`, `repository_url`, optional `upstream_url`, `license_note`, `summary`). Machine-local paths and credentials are forbidden and rejected by `load_external_tools()`.
  - Host-local launch paths (`executable`, `app_dir`, `data_dir`) live exclusively in the external `config.json` under `external_tools.<config_key>`. Missing entries leave the tool unconfigured rather than failing startup.
- **Launch/observe only**: `ExternalToolLauncher` performs detached literal-argument handoff (`shell=False`) and never takes ownership of the external application's process lifecycle, database, or account state.
- **Explicit demo mode**: `--demo` uses `DemoExternalToolAdapter` and never reads host paths or spawns real processes.
- **Remote projection**: Public exports include `src/ai_workbench/external_tools.json`, this contract, the launcher module and its tests, and link to each tool's companion repository without bundling its code.
