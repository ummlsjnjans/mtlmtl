# Changelog

## 0.2.1 — Malie System identification

- Added a read-only Malie System PE inspector (PE32/PE32+, import table, embedded engine markers).
- Added shallow inventory for likely Malie LIB/LIBP/LIBU/DAT resources and `data/system/exec.dat`.
- Added a Malie adapter that clearly blocks extraction and patch writing until a real game archive/EXEC round trip is tested.
- Added `scripts/inspect_malie.py` and synthetic PE/inventory tests.
- Documented the probable Kami no Yu target and external tool research.
- 59 automated tests pass.

## 0.2.0 — Visual-novel patch workflow

- Re-centered the application on file-based visual-novel localization and English patch creation; no OCR or on-screen overlay workflow.
- Added native extraction and reinsertion for RPG Maker MV/MZ JSON, loose Ren'Py `.rpy` scripts/string tables, loose KAG/Kirikiri `.ks`, and TyranoScript loose scenario `.ks` files.
- Added an optional, separately installed VNTextPatch-net8 backend for additional engine formats.
- Added JSON/CSV import, translation-only `.kbpatch` interchange, and installable translation-only ZIP patch generation.
- Added patch application with source-hash preflight, payload integrity checks, backup creation, traversal/symlink/executable rejection, and rollback attempts.
- Changed patch building to stage only engine-written changed files instead of copying or scanning unchanged game assets.
- Added Ollama JSON batch translation, placeholder-preservation validation, local SQLite translation memory, glossary, and project style notes.
- Added DeepL legacy Free and current API Developer free-allowance support, including usage checks and a 1,000,000-character hard stop for Developer keys.
- Added Windows GitHub Actions packaging and a test-before-build step.

Development status: core automated tests pass. The GUI and Windows executable still require a real Windows launch/build test, and VNTextPatch integration still needs a live round-trip against an installed backend and a real game.
