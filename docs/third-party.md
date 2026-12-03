# Third-party attribution

Corinthos source is licensed under the repository's [MPL-2.0](../LICENSE). Third-party code and instruction assets retain their own terms. This inventory describes the pinned core tooling inspected for the 2026-11-29 implementation; it does not relicense dependencies.

| Component | Pinned use | License and retained material |
| --- | --- | --- |
| Ponytail | 5.3.3 main and review instruction bodies | MIT; exact instruction bytes and upstream license retained |
| Graphify (`graphifyy`) | 0.9.102 executable distribution | Apache-2.0, with historical MIT material; `LICENSE`, `LICENSE-MIT` and `NOTICE` retained |
| SQL grammar (`tree-sitter-sql`) | 0.3.13 parser dependency | MIT; installed wheel retains its `dist-info/licenses/LICENSE` |
| GitHub CLI | 2.106.0 Windows portable distribution | MIT; verified upstream archive's `LICENSE` installed at `toolchains/github/LICENSE` |
| LangGraph / SQLite checkpointer | Dependencies declared in `pyproject.toml` | Installed distributions retain their own metadata/notices; no vendor source fork is supplied |

Bundled notices live under `src/corinthos/resources/core_tooling/licenses/ponytail/` and `licenses/graphify/`. `core_tooling/manifest.json` records upstream URLs, selected versions and exact asset digests. Git attributes preserve vendor bytes so a checkout cannot silently invalidate those digests.

Upstream sources checked on 2026-11-29:

- Ponytail: https://github.com/DietrichGebert/ponytail
- Graphify pinned release: https://github.com/Graphify-Labs/graphify/tree/v0.9.102
- Graphify pinned notices: https://github.com/Graphify-Labs/graphify/blob/v0.9.102/LICENSE , https://github.com/Graphify-Labs/graphify/blob/v0.9.102/LICENSE-MIT and https://github.com/Graphify-Labs/graphify/blob/v0.9.102/NOTICE

The manual exporter retains these notices alongside copied source/resources. Available instruction assets, actual loading and executable receipts are distinct evidence. None is a performance, model-compliance or billing guarantee.

Windows GitHub CLI is pinned separately in `platform/windows/github-cli.json`, with exact archive size and SHA-256 checked before staging. Its license was verified from the pinned archive on2026-12-03. Upstream release: https://github.com/cli/cli/releases/tag/v2.106.0 . The manual engine export does not copy this executable; it can use a separately installed GitHub CLI. SQL parser notices were checked in the installed0.3.13distribution on2026-12-03.
