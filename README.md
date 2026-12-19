# KotoBridge

**A standalone visual-novel translation and English patching studio.** KotoBridge identifies game script formats, extracts dialogue and character names, translates and reviews every line, reinserts text with the matching engine parser, and creates delta-only game patches.

KotoBridge has its own application, translation workflow, project format, engine host, and patch installer. **Engine parsers are built into KotoBridge. There is no separate VNTextPatch installation, executable, or runtime download.**

KotoBridge edits game files and scripts. It is not an on-screen OCR translator.

> Development build 0.4.1. Engine-format detection is not a promise that every game edition is compatible: packed, encrypted, modified, or unusual titles may need format-specific validation.

## What it does

- Detects known game layouts and script formats, and asks you to choose when file extensions are ambiguous.
- Uses KotoBridge ArchiveCore, an in-process archive registry. ZIP/ZIP64 uses a Rust reader; existing KotoBridge XP3 and Malie LIB/LIBU readers are reused directly. Archive extraction does not launch a second application or console helper.
- Extracts dialogue, narration, choices, character names, and selected UI strings into a searchable translation table.
- Preserves source paths, stable entry identifiers, speaker context, placeholders, markup, and engine-specific serialization.
- Translates in batches with nearby dialogue context, glossary/style notes, and local SQLite translation memory.
- Supports the official DeepL API and optional offline Argos Translate. KotoBridge does not bundle, launch, or connect to a local model server.
- Saves projects locally and exports a separate translated copy for testing.
- Builds installable ZIP patches from only the changed script/data files. Unchanged images, music, voice, movies, and other game assets are not staged or packaged.
- Verifies original-game hashes before applying a patch, creates backups, rejects unsafe paths and executable payloads, and attempts rollback if installation fails.
- Exports a data-only `.kbpatch` for sharing translation work between KotoBridge projects. A `.kbpatch` is not an installable game patch.

## Built-in engine support

The parsers below are included in KotoBridge's native EngineCore library. The core includes the upstream engine-specific disassemblers, serializers, and reinsertion routines with KotoBridge integration and safety changes. It is not invoked as another program.

| Engine | Built-in formats |
|---|---|
| AdvHD | `.ws2` |
| ArcGameEngine | `.bin` |
| Artemis | `.asb`, `.ast`, `.art`; explicit text mode for selected `.txt` files |
| Buriko General Interpreter / Ethornell | `.bgi` |
| CatSystem2 | `.cst` |
| Cyberworks C,system | `.a0` |
| KaGuYa | `message.dat` |
| KiriKiri / KAG | loose `.ks`, `.soc`, selected `.txt`, and standard unencrypted XP3 `.ks` entries |
| KiriKiri TJS | `.tjs` source and compiled scripts, selected internally by the file signature |
| Majiro | `.mjo` |
| Musica | `.sc` |
| Mware | `.nut` |
| Propeller / Stuff Script | `.msc` |
| Qlie | `.s` |
| RealLive | `.txt` |
| Ren'Py | `.rpy` source and extracted string tables |
| ShSystem | `.hst` |
| Silky's / AI6WIN | `.map`, `.mes` |
| Softpal | `script.src`, with its companion data files |
| SystemNNN | `.nnn`, `.spt` |
| TmrHiroAdvSystem | `.srp`, selected `.txt` scripts |
| Whale | `.txt` |
| YU-RIS | indexed YU-RIS script folders using `yst_list.ybn` |
| Malie System | loose EXEC, native plain/profile-encrypted LIB/LIBU, plus EXEC entries from archive formats registered in ArchiveCore when the Malie VM parser validates them; dialogue, narration, names, choices and available speaker/chapter context |

KotoBridge also has native adapters for RPG Maker MV/MZ JSON data, loose TyranoScript scenario files, loose and standard unencrypted XP3 KAG scripts, and CSV/JSON string tables. These formats share the same translation editor and patch installer.

### Engine selection and format ambiguity

Some formats share extensions. A `.txt` file can belong to RealLive, Whale, TmrHiro, KiriKiri, or Artemis; `.bin` files are not automatically assumed to be ArcGameEngine data. KotoBridge presents the applicable built-in choices instead of guessing. KiriKiri TJS uses its own signature check to distinguish source from compiled scripts.

A format being recognized does not mean every title built with it is supported without adjustment. KotoBridge supports standard XP3 archives with plain or zlib-compressed indexes and plain or zlib-compressed segments when KAG `.ks` scripts are present. Encrypted XP3 entries, continuation-index chains, executable-embedded XP3 files, and game-specific scrambling still need individual investigation. KotoBridge will not silently rewrite an unknown archive.

### Current archive and game-layout boundaries

The engine table describes built-in parser integration. It does not claim that every title, edition, archive variant, or encoding has passed a real-game test. These are the main limits to keep in mind:

| Engine / adapter | Current boundary |
|---|---|
| Malie System | Loose EXEC and plain LIB/LIBU/SDP are supported. Encrypted LIBP/LIBU support includes built-in Kaminoyu Camellia plus local per-game Camellia/CFI profiles; only validated directory indexes are accepted. MGF and DZI image assets are not yet handled by the translation editor. |
| KiriKiri / KAG | Loose `.ks`, `.soc`, and TJS parsing is built in. Standard unencrypted XP3 archives with `.ks` scenario entries can be extracted and rebuilt. Encrypted entries, continuation-index chains, and game-specific scrambling are not included. |
| TyranoScript | The separate project adapter handles loose `data/scenario/*.ks` files. Packed `app.asar` projects are not supported by that adapter. |
| Ren'Py | Loose `.rpy` source and available extracted string tables are supported. Compiled-only `.rpyc` decompilation and `.rpa` archive rebuilding are not included. |
| YU-RIS | Indexed scripts selected through `yst_list.ybn` are supported. Additional YPF archive workflows remain future work. |
| RPG Maker | The separate adapter targets MV/MZ JSON data. XP, VX, and VX Ace Ruby Marshal / archive workflows are not included. |
| Other EngineCore parsers | Parser integration is present for the formats in the table, but each title still needs representative extraction/reinsertion validation before its compatibility can be treated as confirmed. |

### What is built in

- `native/KotoBridge.EngineCore/`: the integrated parser, disassembler, and reinsertion source.
- `native/KotoBridge.EngineHost/`: the self-contained script-engine host used internally by the Python application.
- `native/kotobridge-archive/`: the Rust/PyO3 ZIP reader extension. It is loaded in-process by KotoBridge; it is not a second executable.
- The Windows build bundles both native components inside the single KotoBridge application folder. Users do not install .NET or Rust separately to run the release build.
- The imported engine code retains its MIT license and attribution in [UPSTREAM-NOTICE.md](native/KotoBridge.EngineCore/UPSTREAM-NOTICE.md) and [UPSTREAM-LICENSE.txt](native/KotoBridge.EngineCore/UPSTREAM-LICENSE.txt).

The upstream project used as a source reference is [VNTextPatch-net8](https://github.com/rafael-vasconcellos/VNTextPatch-net8). Its parsers were integrated into KotoBridge's EngineCore; KotoBridge does not run its CLI or require its release downloads. KotoBridge's GUI, translation services, JSONL project bridge, app packaging, and safe delta patch installer are maintained here.

## Malie System

KotoBridge includes a built-in Malie VM EXEC parser and rebuilder in `native/KotoBridge.EngineCore/Malie/MseLib`. It extracts dialogue, chapter/speaker context, character names and choices from loose EXEC files and entries inside the native plain or profile-encrypted LIB/LIBU readers. It recognises the `.sdp` alias used by Malie LIB-family archives. The parser is integrated from the MIT-licensed [MalieScriptEditor MSELib](https://github.com/Gertram/MalieScriptEditor), with attribution and license preserved in the source tree.

Project creation can also read entries from formats registered in KotoBridge ArchiveCore. The archive reader only identifies and extracts the container; the built-in Malie VM parser must still validate the extracted EXEC and return translatable rows. A filename such as `system/exec.dat` is not enough to prove that its contents use the supported Malie VM layout.

**Compatibility boundary:** some Malie releases use additional or modified container and EXEC layouts. Unsupported layouts are reported as such; KotoBridge does not reinterpret arbitrary data as dialogue, guess encryption keys, or modify original game files. Encrypted LIBP/LIBU support requires a matching title profile and validated directory structures. KotoBridge includes the Kaminoyu Camellia profile and supports local Camellia/CFI profiles with exact title-specific key data. Archive-backed project entries remain read-only for patch export unless a matching KotoBridge writer has passed round-trip tests.

The Malie host requires a byte-identical parse/save round trip before accepting an EXEC and validates rebuilt EXEC files before staging them. Native LIB/LIBU archive writers reopen rebuilt containers and verify changed entries. Untouched game payloads are kept unchanged where the native writer permits it.

### Custom encrypted Malie profiles

For another Malie title with a verified title-specific scheme, put `kotobridge-malie-profile.json` beside the game executable. The key data must come from a verified profile for that exact title; the example values below are placeholders and will not decrypt a real game.

```json
{
  "name": "Game title",
  "algorithm": "cfi",
  "alignment": 4096,
  "key": "<64 hexadecimal characters>",
  "rotate_key": [305419896, 2596069104, 253635900, 1264216440]
}
```

For Camellia, set `"algorithm": "camellia"` and provide `"key"` as 52 unsigned 32-bit expanded-key values. Candidate archives are accepted only after the decrypted LIBP/LIBU structure validates. Keep this local profile out of source-control commits and translation patches.

## In-process ArchiveCore

KotoBridge uses its own archive-provider registry. Archive handlers run inside the KotoBridge process; there is no GARbro executable, separate archive application, or command-window helper.

Current readers are deliberately explicit:

| Format | Reader | Current boundary |
|---|---|---|
| ZIP / ZIP64 | Rust extension, in-process | Validated listing and selected-entry extraction. Rebuilding translated ZIPs is not enabled yet. |
| KiriKiri XP3 | KotoBridge native reader | Standard unencrypted XP3 and the existing KAG `.ks` translation/rebuild path. Encrypted and continuation-index variants are not enabled. |
| Malie LIB / LIBU | KotoBridge native readers | Plain archives and separately profile-validated encrypted variants through the Malie adapter. |

An archive suffix is only a search hint. Formats such as `.dat`, `.arc`, and `.pak` are shared by unrelated engines, so KotoBridge does not claim to open them from their extensions alone. Unknown headers are reported instead of guessed. Additional readers are added individually with bounds checks, synthetic fixtures, selected-entry extraction tests, and writer round-trip tests before writable support is exposed.

The format research index includes module names, source paths and upstream links from GARbro. It is documentation/reference metadata only; none of GARbro's runtime code is bundled or executed. See [ArchiveCore architecture and support boundaries](docs/archive-core.md) and [archive-format research references](docs/archive-format-research.md).

## Translation providers

### DeepL API

KotoBridge supports the official DeepL API. API keys are stored through the operating system credential store when available; Developer-key usage is checked before requests and capped to avoid unexpected paid usage.

### Argos Translate

Argos is an optional offline translation provider:

```powershell
pip install -e ".[local-argos]"
```

Install a suitable language pair using Argos Translate. Quality and language coverage depend on the selected model.

### DeepL API free allowance

KotoBridge supports existing legacy API Free keys ending in `:fx` through `https://api-free.deepl.com`, and newer API Developer keys through `https://api.deepl.com`. For an unmarked Developer key, KotoBridge checks DeepL's `/v2/usage` response, blocks accounts reporting a higher-than-free tier limit, and applies its own hard stop at 1,000,000 source characters. If usage cannot be verified, it refuses to send the key. Developer allowance is one-time and does not reset.

KotoBridge does not claim that unofficial public translation proxies are unlimited or guaranteed. Local translation is the no-per-character-fee option when the model and compute are already available.

## Run from source on Windows

Requirements for a source/developer build: Python 3.10+, the .NET 10 SDK, and the stable Rust toolchain. The published Windows release bundles the self-contained engine host and the Rust archive extension, so end users do not need those development tools.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e .
$env:PYO3_PYTHON = (Get-Command python).Source
cargo build --release --manifest-path native/kotobridge-archive/Cargo.toml
Copy-Item native/kotobridge-archive/target/release/_archive_native.dll src/kotobridge/_archive_native.pyd -Force
dotnet publish native/KotoBridge.EngineHost/KotoBridge.EngineHost.csproj --configuration Release --runtime win-x64 --self-contained true --output native/KotoBridge.EngineHost/bin/Release/net10.0/win-x64/publish
python -m kotobridge
```

Run the test suite:

```powershell
python -m pip install pytest
python -m pytest -q
```

The GitHub Actions workflow builds EngineCore, runs tests, bundles the native host into the PyInstaller app, and publishes a standalone Windows ZIP.

## Typical workflow

1. Select **Open game folder**. KotoBridge detects the project layout and available built-in script formats.
2. When an extension is ambiguous, choose the engine matching the game. For YU-RIS, select the folder containing its `yst_list.ybn` index.
3. Review extracted strings, speaker names, and file paths. Confirm the parser found dialogue rather than unrelated metadata or code before translating.
4. Select source/target languages and a provider. Add project glossary and style notes for consistent character names and voice.
5. Use **Translate missing**, then review and edit the results. Automatic translation is a draft, not a guarantee of natural localization.
6. Save the project. The `.kotobridge.json` file stores translation work, not the game itself.
7. Use **Export translated copy** for local testing, or **Build installable .zip patch** for a delta-only patch.
8. To install a ZIP patch, use **Patch > Apply installable ZIP patch**, select the matching game folder, and confirm. KotoBridge checks the original file hashes and creates a backup before writing.

## Safety and compatibility

- Opening, extracting, translating, and exporting do not modify the original game folder.
- Patch installation modifies the selected game only after explicit confirmation and complete hash/path validation.
- Protected variables, markup, and engine tokens are checked before text is written back.
- Executables, launchers, and common script-launcher extensions are excluded from installable translation patches. KotoBridge also disables the upstream YU-RIS helper that would otherwise patch the game executable automatically.
- Encrypted or unknown archives are not rewritten by guesswork.
- Do not distribute original game assets or scripts unless you have the rights to do so. Translation patches should include only the changed files needed to apply the translation.
- Never commit game files, private scripts, API keys, or local credentials to this repository.

## Development status

The Python project, extraction bridge, translation editor, and delta patch installer have automated tests. The native C# engine host is built by Windows CI. Integrated parsers still need real-game round-trip testing across representative game editions; unit tests and format detection alone do not establish compatibility for every title.

See [the engine roadmap](docs/engine-roadmap.md), [the format research notes](docs/research.md), and the upstream source attribution files in `native/KotoBridge.EngineCore/`.

## License

KotoBridge application code is MIT-licensed. Integrated upstream engine code retains its MIT attribution and license notice. External translation providers, optional models, and game files remain under their own terms.
