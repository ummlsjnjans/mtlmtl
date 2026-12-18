# KotoBridge

**Free-first visual-novel localization and English patching studio.** KotoBridge extracts dialogue and character names from supported game files, translates them with local or optional online providers, lets you review every line, and rebuilds a translated copy or an installable patch ZIP.

KotoBridge edits game files and scripts. It is **not** an on-screen OCR translator.

> Development build 0.2.1. Engine support is adapter-based and game-specific: an engine being listed by a backend does not guarantee every title made with it can be extracted without extra work.

## What it does

- Detects supported game layouts and extracts dialogue, narration, choices, character names, and selected UI strings.
- Keeps source text, translations, file paths, stable entry identifiers, and context in a local project file.
- Provides a searchable, editable translation table, untranslated-only filtering, auto-save, glossary, and project style notes.
- Translates in batches with nearby dialogue context, protected placeholders, and a local SQLite translation memory.
- Uses local Ollama models by default, with optional offline Argos Translate and guarded DeepL free allowances.
- Exports a separate translated game copy for testing.
- Builds a **translation-only installable ZIP patch** directly from engine adapter output. Only modified script/data files are staged and hashed; unchanged background, music, voice, and video assets are not packaged. Executables and common launcher/script files are excluded.
- Exports a `.kbpatch` that contains translation data and source identifiers only. This is for sharing/reusing translation work, not an installable game patch.

## Current engine support

### Native KotoBridge adapters

| Engine / format | Current support | Important limits |
|---|---|---|
| RPG Maker MV / MZ | JSON databases, event dialogue, choices, common terms | XP/VX/VX Ace Marshal archives are not implemented yet |
| Ren'Py | Loose `.rpy` scripts: dialogue, narration, menu choices, selected screen text; generated string tables | Compiled-only `.rpyc` games and some complex/multiline constructs are not supported yet |
| KAG / Kirikiri | Loose `.ks` files in common scenario folders | Packed `.xp3` games are not claimed as patchable by the native adapter |
| TyranoScript / TyranoBuilder | Loose `data/scenario/*.ks` scripts | `app.asar` and packed `.xp3` builds are not yet handled by the native adapter |
| CSV / JSON | Import and export structured strings | These are string-table projects, not automatic engine detection |
| Malie System | Read-only PE detection and shallow archive/EXEC inventory | Extraction/repacking is intentionally disabled until the exact game archive and EXEC files pass round-trip tests |

### Malie System investigation

KotoBridge can identify Malie System executables without running them. The probe reads PE headers, import names, and embedded product strings, then inventories likely root-level LIB/LIBP/LIBU/DAT files and `data/system/exec.dat`. It does not open or modify archives during detection.

The supplied `malie.exe` was confirmed as 32-bit PE32, imports `kDays.dll`, and contains an embedded `Malie System` string. The surrounding folder is named `Kaminoyu`, suggesting the target is *Kami no Yu*. A separate [malie-tool project](https://github.com/raavqs/malie-tool) lists Kami no Yu as a possible compatibility target and advertises LIB/LIBP/LIBU plus EXEC support; this is not a guarantee for every game edition. KotoBridge does not bundle that tool.

**Important:** Malie extraction, reinsertion, and playable patch generation are still disabled. The `data` folder and any actual LIB/LIBP/LIBU/EXEC resources were not included with the uploaded executable/screenshot, so the exact archive profile and script layout cannot yet be verified. See [the Malie investigation notes](docs/malie-kaminoyu.md).

### Optional multi-engine backend: VNTextPatch-net8

KotoBridge can call a separately installed [VNTextPatch-net8](https://github.com/rafael-vasconcellos/VNTextPatch-net8) executable for additional visual-novel formats. Its MIT-licensed backend advertises support for AdvHD, ArcGameEngine, Artemis, Buriko General Interpreter / Ethornell, CatSystem2, Cyberworks C,system, KaGuYa, Kirikiri, Majiro, Musica, Mware, Propeller / Stuff Script, RealLive, Ren'Py, ShSystem, Silky's / AI6WIN, Qlie, Softpal, SystemNNN, TmrHiroAdvSystem, Whale, and YU-RIS.

KotoBridge currently auto-detects a subset with distinctive file extensions (for example `.ws2`, `.asb`, `.ast`, `.cst`, `.a0`, `.mjo`, `.sc`, `.nut`, `.msc`, `.hst`, `.mes`, `.s`, `.spt`, `.nnn`, `.srp`, `.ybn`, `message.dat`, and `script.src`). Ambiguous formats such as generic `.txt` and `.bin` files are not guessed automatically. Some individual games still need custom parser settings or a clean folder containing only scenario files. The backend's advertised engine list is not a guarantee that every title can be extracted with default settings.

#### Install the optional backend on Windows

1. Download a Windows release from the [VNTextPatch-net8 releases page](https://github.com/rafael-vasconcellos/VNTextPatch-net8/releases).
2. Extract it to a folder you control.
3. Restart KotoBridge. It checks the command name `VNTextPatch.exe`, the standard `%LOCALAPPDATA%\Programs\VNTextPatch` install folder, and common user-local tool folders.
4. To point to a custom location, set `KOTOBRIDGE_VNTPATH` to the full path of `VNTextPatch.exe` before starting KotoBridge.

Example PowerShell session variable:

```powershell
$env:KOTOBRIDGE_VNTPATH = "C:\Tools\VNTextPatch\VNTextPatch.exe"
python -m kotobridge
```

The optional backend is not bundled into KotoBridge. KotoBridge invokes its documented `extractlocal` and `insertlocal` commands using JSONL files; the translations and project management remain in KotoBridge.

## Translation providers

### Local Ollama

The default provider is Ollama. Install Ollama separately and download a model that fits your computer. KotoBridge currently defaults to `qwen2.5:7b`; set `KOTOBRIDGE_OLLAMA_MODEL` to another installed model. Models are not bundled. The source text stays local unless the model or user configuration sends it elsewhere.

### Argos Translate

Argos is an optional offline provider. Install it with:

```powershell
pip install -e ".[local-argos]"
```

Then install the required Argos language pair. Quality and language coverage depend on the downloaded model.

### DeepL API free allowance

KotoBridge supports existing legacy API Free keys ending in `:fx` through `https://api-free.deepl.com`, and newer API Developer keys through `https://api.deepl.com`. For an unmarked Developer key, KotoBridge first checks DeepL's `/v2/usage` response, blocks accounts whose reported limit is above the free-tier range, and applies its own hard stop at 1,000,000 source characters total. If usage cannot be verified, it refuses to send the key. The Developer allowance is one-time and does not reset; once used, switch to a local provider. A user-upgraded paid account or subscription can have separate billing terms, so keep the account on the free Developer plan. KotoBridge does not provide unlimited online translation.

### No fake unlimited-free service

Unofficial public translation proxies can disappear, rate-limit, or change terms. KotoBridge will not pretend that a third-party endpoint is unlimited or guaranteed. Local translation is the reliable no-per-character-fee path, assuming the user already has the compute and model installed.

## Run from source on Windows

The application source is under `src/kotobridge/`; tests are under `tests/`.

1. Install Python 3.10 or newer.
2. Open PowerShell in the repository directory.
3. Run:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e .
python -m kotobridge
```

To run the test suite:

```powershell
python -m pip install pytest
python -m pytest -q
```

## Typical workflow

1. Select **Open game folder**. KotoBridge detects a native adapter or an optional VNTextPatch-compatible file layout.
2. Review the extracted source lines and character names. Check that the extraction contains dialogue rather than code, metadata, or unrelated strings.
3. Set source/target languages, configure a translation provider, and add project glossary/style notes.
4. Use **Translate missing**. Review and edit every result; automatic translation is a draft, not a guarantee of natural localization.
5. Save the project. The local `.kotobridge.json` file stores translation work, not the game itself.
6. Use **Export translated copy** for local testing.
7. Use **Build installable .zip patch** to create a distributable patch containing only changed script/data files. KotoBridge stages those files directly, rather than copying every game asset.
8. To install a patch, open **Patch > Apply installable ZIP patch**, select the patch and the matching original game folder, and confirm. KotoBridge verifies the original file hashes, creates a backup of every overwritten file, and refuses a mismatched game version before writing anything.
9. Use **Export translation patch** to share only translated lines and source identifiers with another KotoBridge project. A `.kbpatch` is not a playable game patch.

## Safety and compatibility rules

- The original game folder is never modified by extraction, translation, or export. The separate patch-install action modifies it only after an explicit confirmation and complete preflight validation.
- Unknown archives are not rewritten. A backend must pass extraction/reinsertion round-trip tests before it is advertised as supported.
- Protected variables, markup, and engine tokens are checked before translations are written back.
- The installable ZIP exporter asks each engine adapter to stage only changed script/data files, hashes those candidates against originals, omits unchanged files, and excludes executable/script-launcher extensions.
- KotoBridge does not package original games, executables, audio, or artwork in a translation patch.
- Do not distribute game files or assets unless you have the rights to do so. A translation patch should contain only the modified files needed to apply the translation.
- Never commit API keys, local model credentials, private game files, or copyrighted game scripts to the public repository.

## Development status

The extraction, translation, project, patch-package, and patch-installer modules have automated tests. The GUI and Windows executable still need a real Windows launch/build test. The optional VNTextPatch executable integration is mocked in tests and has not yet been exercised against a real installed backend/game in this environment. Packed XP3, compiled-only Ren'Py, encrypted archives, Unity asset bundles, Unreal localization packages, and arbitrary proprietary containers are not implemented by the native adapters.

See [docs/malie-kaminoyu.md](docs/malie-kaminoyu.md) for the Malie-specific investigation and [docs/engine-roadmap.md](docs/engine-roadmap.md) for planned adapters and compatibility targets.

## License

KotoBridge source is MIT-licensed. External tools, models, providers, and game files remain under their own licenses and terms; their inclusion or availability is not implied by the KotoBridge license.
