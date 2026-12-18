# Research notes and third-party integration

This project is a file-based visual-novel localization and patching workbench. The user flow is: identify/extract game scripts, translate and review strings, reinsert them into the game files, and package only the changed files as a patch.

## Strong reference projects

### VNTextPatch-net8

- Repository: https://github.com/rafael-vasconcellos/VNTextPatch-net8
- License: MIT (repository's LICENSE file).
- Role in KotoBridge: optional external parser/reinserter for engine formats not yet handled by native adapters.
- CLI workflow: \`extractlocal <source> <scripts>\` and \`insertlocal <source> <scripts> <patched>\`. Its current README supports JSONL output by default; KotoBridge translates \`name\`, \`names\`, and \`message\` fields, then asks the tool to reinsert them.
- Supported formats listed by its README include AdvHD, ArcGameEngine, Artemis, Ethornell/BGI, CatSystem2, Cyberworks C,system, KaGuYa, Kirikiri, Majiro, Musica, Mware, Propeller/Stuff Script, RealLive, Ren'Py, ShSystem, Silky's/AI6WIN, Qlie, Softpal, SystemNNN, TmrHiroAdvSystem, Whale, and YU-RIS.
- Limitations: not every title made with a listed engine works without additional configuration or a game-specific parser. Some KiriKiri/KAG titles require game-specific character-name parsing.
- KotoBridge does not currently bundle its code. It discovers a separately installed executable or a user-configured path, and calls its documented CLI.

### RPGMTL

- Repository: https://github.com/MizaGBF/RPGMTL
- Useful formats: JSON, JavaScript, CSV, INI, TXT, Ruby Marshal, RGSS archives, Ren'Py \`.rpy\`, KAG \`.ks\`/\`.tjs\`, YU-RIS, and other script formats.
- Useful design reference: extraction into editable translation data and safe reinsertion. Its documentation warns that user-defined patch/fix code can execute, which supports KotoBridge's decision to keep \`.kbpatch\` data-only and never execute patch scripts.
- The exact license and any code reuse must be checked against the repository's current LICENSE before considering it as a dependency. No RPGMTL source code is copied into KotoBridge.

### Wolf Trans

- Repository: https://github.com/elizagamedev/wolftrans
- License: MPL-2.0.
- Useful reference for extracting and reinserting WOLF RPG Editor strings while keeping a separate translation-patch directory.
- Not integrated yet.

### KirikiriTools

- Repository: https://github.com/arcusmaximus/KirikiriTools
- Useful for understanding scrambled/compressed KiriKiri scripts and XP3 workflows.
- Some functionality is Windows-specific and some games need their own decryption handling. KotoBridge does not modify encrypted archives or add proxy DLLs automatically.

## Research decisions

1. Keep file patching separate from on-screen OCR/overlay translation. Screen translation is not a goal of this project.
2. Keep translation UI, glossary, translation memory, provider selection, and project files in KotoBridge; use dedicated engine parsers/reinserters where they are more reliable.
3. Never rewrite an unknown or encrypted archive. An engine adapter must pass extraction/reinsertion round-trip tests before support is advertised.
4. Preserve variables, markup, and engine control tokens. Reject translations that drop protected tokens.
5. Keep the original installation untouched. Build a separate translated copy for testing.
6. Make distributable patches delta-only: each engine adapter writes only modified script/data files to staging, KotoBridge hashes those candidates against their originals, omits unchanged files, and excludes executable/launcher extensions. This avoids copying or hashing large unrelated assets.
7. Keep \`.kbpatch\` as a translation-data interchange format. It contains strings and source identifiers only, not executable patch scripts or game data.
8. Prefer local models and official provider APIs. Unofficial free endpoints are not guaranteed or unlimited.
9. Keep API keys on the user's machine. Never embed a shared key in the app or repository.

## DeepL API status checked 2026-12-18

DeepL's current Help Center says the API Developer plan has a one-time total allowance of 1,000,000 translated characters, after which the account must upgrade; the legacy API Free plan is no longer available to new subscribers. DeepL's current Developer quickstart uses \`https://api.deepl.com\`. KotoBridge supports both existing \`:fx\` legacy Free keys (using \`api-free.deepl.com\`) and Developer keys without that suffix. For Developer keys it first queries \`/v2/usage\`, refuses accounts reporting a higher-than-free tier limit, and applies its own hard stop at 1,000,000 source characters before sending each batch. If usage cannot be verified, the key is blocked.

## External sources

- [VNTextPatch-net8 README and engine list](https://github.com/rafael-vasconcellos/VNTextPatch-net8#readme)
- [VNTextPatch-net8 CLI usage](https://github.com/rafael-vasconcellos/VNTextPatch-net8#usage)
- [RPGMTL README](https://github.com/MizaGBF/RPGMTL)
- [Wolf Trans](https://github.com/elizagamedev/wolftrans)
- [KirikiriTools](https://github.com/arcusmaximus/KirikiriTools)
- [DeepL API plans](https://support.deepl.com/hc/en-us/articles/360021200939-DeepL-API-plans)
- [DeepL API key guide](https://support.deepl.com/hc/en-us/articles/360020695820-API-key-for-DeepL-API)
- [DeepL for Developers quickstart](https://www.deepl.com/en/developers)

## Malie System / Kami no Yu investigation (2026-12-18)

The supplied \`malie.exe\` was inspected statically only; it was not launched. Its PE32 metadata identifies x86 and the binary contains a \`Malie System\` product/manifest marker and imports \`kDays.dll\`. KotoBridge's read-only probe reports \`very-high\` confidence for Malie System.

The surrounding File Explorer folder is named \`Kaminoyu\`, suggesting the target is *Kami no Yu*. A separate public project, [raavqs/malie-tool](https://github.com/raavqs/malie-tool), advertises LIB, LIBP and LIBU archive listing/extraction/repacking and EXEC text import/export. Its README lists Kami no Yu as an expected compatibility target but explicitly says this is not a complete test report and compatibility is not guaranteed across editions. KotoBridge does not bundle or redistribute this executable. Its repository currently exposes a release binary and documentation rather than an auditable source implementation; check the project's own distribution terms before using it.

Another reference, [sechsKatze/Malie-EXEC-Binary-Text-Tool](https://github.com/sechsKatze/Malie-EXEC-Binary-Text-Tool), is MIT-licensed and documents extraction of \`exec.dat\` into UTF-16LE JSON followed by fixed-size in-place replacement. This is useful format research, but its slot-capacity limitation makes it unsuitable as a general English localization/repacking backend without a real sample and round-trip validation. KotoBridge does not copy its code.

The screenshot shows a \`data\` folder and a 338 MB \`MED-120201(B12-09).bin\` with a matching \`.cue\`. The pair appears to be disc-image media, not evidence of a Malie resource archive; it must not be treated as a patch target without inspection. The actual contents of the \`data\` folder, LIB/LIBP/LIBU archive, or EXEC script were not supplied. Therefore KotoBridge's Malie adapter currently performs safe identification and a shallow inventory only. Extraction, translation write-back and installable Malie patch generation remain disabled pending a real archive/EXEC round-trip test for this exact game edition.
