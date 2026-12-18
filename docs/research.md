# Research notes and third-party integration

This project is a file-based visual-novel localization and patching workbench. The user flow is: identify/extract game scripts, translate and review strings, reinsert them into the game files, and package only the changed files as a patch.

## Strong reference projects

### Integrated native engine source: VNTextPatch-net8

- Source reference: https://github.com/rafael-vasconcellos/VNTextPatch-net8
- Upstream commit integrated: `abd6c85a8447e996b57d73d3c35d4b5397d5b115`
- Upstream license: MIT; the original notice is preserved in `native/KotoBridge.EngineCore/UPSTREAM-LICENSE.txt`.
- KotoBridge contains 123 selected C# engine-core source files under `native/KotoBridge.EngineCore/`, with the namespace adapted to `KotoBridge.EngineCore`.
- The parsers and reinserters are compiled into KotoBridge's internal EngineCore and hosted by `native/KotoBridge.EngineHost/`. The Windows release publishes this host as a self-contained executable inside the KotoBridge app folder. KotoBridge does not execute or require the upstream VNTextPatch CLI, a separate installation, or a separately downloaded runtime.
- The Python application sends structured JSONL extraction/insertion operations to the bundled host. Translation, project files, glossary, translation memory, provider selection, UI, and delta patch packaging remain KotoBridge-owned.
- KotoBridge modifications include explicit parser selection when extensions overlap, safe bounded script-file enumeration, structured parser error reporting, standard JSONL string handling for plain-text TJS, and disabling the upstream YU-RIS path that could patch a game executable automatically.
- Optional spreadsheet, Google Docs, Markdown, and YAML interchange features from the upstream application were not included; KotoBridge has its own translation project and CSV/JSON interchange.
- The upstream project's advertised list is a format-support map, not a per-title guarantee. Encrypted, packed, modified, or version-specific game resources still require real-game extraction/reinsertion tests.

### Integrated engine families

AdvHD, ArcGameEngine, Artemis, Buriko General Interpreter/Ethornell, CatSystem2, Cyberworks C,system, KaGuYa, KiriKiri/KAG (including KAG text and SOC), KiriKiri TJS (source and compiled), Majiro, Musica, Mware, Propeller/Stuff Script, Qlie, RealLive, Ren'Py, ShSystem, Silky's/AI6WIN, Softpal, SystemNNN, TmrHiroAdvSystem, Whale, and YU-RIS are represented in the built-in catalog. The actual extension-to-parser mapping and disambiguation behavior is maintained in `src/kotobridge/engines/native_engine.py` and `native/KotoBridge.EngineHost/Program.cs`.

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
2. Keep translation UI, glossary, translation memory, provider selection, project files, and the engine runtime inside KotoBridge. EngineCore parsers are compiled into the app rather than launched as separate programs.
3. Never rewrite an unknown or encrypted archive. An engine adapter must pass extraction/reinsertion round-trip tests before support is advertised.
4. Preserve variables, markup, and engine control tokens. Reject translations that drop protected tokens.
5. Keep the original installation untouched. Build a separate translated copy for testing.
6. Make distributable patches delta-only: each engine adapter writes only modified script/data files to staging, KotoBridge hashes those candidates against their originals, omits unchanged files, and excludes executable/launcher extensions. This avoids copying or hashing large unrelated assets.
7. Keep \`.kbpatch\` as a translation-data interchange format. It contains strings and source identifiers only, not executable patch scripts or game data.
8. Prefer local models and official provider APIs. Unofficial free endpoints are not guaranteed or unlimited.
9. Keep API keys on the user's machine. Never embed a shared key in the app or repository.
10. Release builds must bundle the native engine host self-contained; end users must not install .NET or a separate engine parser.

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

The supplied `malie.exe` was inspected statically only; it was not launched. Its PE32 metadata identifies x86 and the binary contains a `Malie System` marker and imports `kDays.dll`. The surrounding File Explorer folder is named `Kaminoyu`, suggesting *Kami no Yu*, but this title identification is inferred from the folder name.

### Native VM parser integration

- Integrated the 23 non-AssemblyInfo C# source files from [Gertram/MalieScriptEditor MSELib](https://github.com/Gertram/MalieScriptEditor) under `native/KotoBridge.EngineCore/Malie/MseLib/`.
- The source is MIT-licensed; its notice and full license are preserved in that folder.
- KotoBridge's own EngineHost exposes `malie-extract` and `malie-insert` commands; users do not install or launch MSEditor.
- The adapter extracts dialogue, chapter/speaker context, names, and choices from loose EXEC files. It skips VM labels and chapter metadata as translation rows.
- A no-change parse/save must be byte-identical before extraction. Reinsertion verifies source row identity and role, rebuilds the EXEC, reparses it, and requires a second byte-identical save before staging.
- KotoBridge's delta patch pipeline packages only changed loose EXEC files, not unrelated resources.

### Archive boundary and exact-game status

GARbro's MIT Malie archive readers are a format reference for plain LIB, Unicode-name LIBU, encrypted LIBP, and nested archive records. The current KotoBridge Malie adapter does not yet unpack or rebuild those containers. LIBP uses game-specific Camellia/CFI schemes and profiles; no key scheme is guessed. Archive-only games receive a clear unsupported-container error.

The earlier screenshot showed a 338 MB `MED-120201(B12-09).bin` with a matching `.cue`; this appears to be disc-image media, not proof of a Malie resource archive. The actual `data` contents, LIB/LIBP/LIBU archive, and EXEC script for the user's target were not provided. Consequently, this is a native loose-EXEC implementation milestone, not confirmation that the user's *Kami no Yu* edition is fully patchable. It still needs exact-game round-trip and in-game validation.

References: [Gertram/MalieScriptEditor](https://github.com/Gertram/MalieScriptEditor), [GARbro Malie archive readers](https://github.com/morkt/GARbro/tree/master/ArcFormats/Malie), [Malie EXEC slot reference](https://github.com/sechsKatze/Malie-EXEC-Binary-Text-Tool), and [raavqs/malie-tool release project](https://github.com/raavqs/malie-tool).
