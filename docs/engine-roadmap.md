# Engine and archive roadmap

The list below is a development target, not a promise that every game using an engine will work. A supported adapter must be verified against representative sample files and pass a no-original-modification test plus an extraction/reinsertion round trip.

## Priority 1: common visual-novel engines

| Engine | Main formats / tools | Planned work |
|---|---|---|
| Ren'Py | `.rpy`, `.rpyc`, `.rpa` | Handle conditional strings, multiline literals, source-map metadata, compiled-source workflows where legally and technically supported |
| Kirikiri / KAG | `.ks`, `.tjs`, `.xp3` | Native XP3 archive support; add safe archive browsing and support common unencrypted/scrambled script variants |
| TyranoScript | `data/scenario/*.ks`, `app.asar` | Patch only supported loose scenario files first; later add a safe ASAR extract/repack adapter |
| NScripter | `.txt`, `.nsa`, `.sar`, `.dat` | Text extraction and archive patching with tested encoding preservation |
| Artemis | `.asb`, `.ast`, `.pfs` | Integrate verified parser/repacker workflow |
| CatSystem2 | `.cst`, `.int` | Investigate unencrypted text extraction and game-specific key limitations |
| YU-RIS | `.ybn`, `.ypf` | Expand the VNTextPatch backend and verify archive rebuild paths |

## Priority 2: RPG-style visual novels and engines

- RPG Maker XP / VX / VX Ace: Ruby Marshal `.rxdata`, `.rvdata`, `.rvdata2`, and RGSSAD archives.
- WOLF RPG Editor: `.dat` and game-specific patch workflow.
- Unity: localization tables and text assets only when the serialized format can be safely parsed and rebuilt; do not blindly rewrite AssetBundles.
- Godot: `.po`, `.mo`, CSV, JSON and project localization resources when available as loose files.

## Translation/editor features

- Scene and chapter grouping, speaker filters, duplicate-line linking, character-name table, and per-character voice/style rules.
- Better neighboring-line context: scene summaries, speaker memory, and glossary enforcement.
- Batch translation queue with pause/resume, retries, and rate-limit handling.
- XLIFF 1.2/2.0, PO/POT, YAML, JSONL, and spreadsheet interchange.
- Dialogue QA: untranslated text, duplicate/near-duplicate terms, placeholder validation, suspiciously short translations, and script syntax validation.
- Patch installer verifies payload hashes and original-game hashes, rejects unsafe paths/symlinks, backs up changed files, and attempts rollback on write failure. Format-specific installers still need testing.

## Safety rules for future adapters

- No archive is rewritten unless its container format and compression/encryption behavior are understood.
- Do not bundle executables, launchers, proxy DLLs, original music, or game artwork in translation-only patches.
- Require an explicit warning and backup plan for any adapter that must replace original game script files.
- Never execute a user-supplied fix script or patch plugin as part of opening a translation project.

## Malie System

- [x] Static PE identification (PE32/PE32+, imported DLL names, embedded engine markers).
- [x] Shallow game-folder inventory for likely LIB/LIBP/LIBU/DAT resources and `data/system/exec.dat`.
- [ ] Inspect a user-provided archive/EXEC from the exact game edition.
- [ ] Determine text encoding, slot structure, and archive profile without writing to the original.
- [ ] Add an extractor that preserves non-text bytes and creates stable source locators.
- [ ] Prove extract -> import edited strings -> rebuild -> verify in a copied game folder.
- [ ] Enable patch-only export only after round-trip and game-launch tests.

Current target: probable *Kami no Yu* based on the local folder name. `malie.exe` static metadata confirms Malie System; the game's `data` directory has not been provided, so script extraction is not yet available.
