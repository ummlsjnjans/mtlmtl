# KotoBridge

A free-first visual-novel localization and English patching workbench. This project edits game files and scripts; it is **not** an on-screen OCR translator.

## Current release snapshot

- Desktop editor and translation project workflow.
- Local Ollama translation, optional Argos Translate, and guarded DeepL free-plan support.
- Searchable translation rows, glossary/style notes, translation memory, placeholder checks.
- Native adapters for RPG Maker MV/MZ, loose Ren'Py, loose KAG/Kirikiri, and TyranoScript.
- Optional separately installed VNTextPatch-net8 bridge for additional visual-novel formats.
- Translation-only project packages and installable ZIP patch infrastructure with hash checks and backups.

The complete source snapshot is in [source/KotoBridge-0.2.1-source.zip](source/KotoBridge-0.2.1-source.zip).

## Malie System / probable Kami no Yu investigation

The user supplied `malie.exe` and a screenshot of a local folder named `Kaminoyu`. Static PE inspection (the executable was **not** run) found:

- 32-bit x86 PE32 executable.
- Imports `kDays.dll`.
- Contains an embedded `Malie System` string.
- Detection confidence: very high.

The likely game target is *Kami no Yu*, based on the folder name. A separate [malie-tool](https://github.com/raavqs/malie-tool) project lists Kami no Yu as an expected compatibility target and advertises LIB/LIBP/LIBU archive handling plus EXEC text import/export. Its own README warns that the compatibility list is not a complete test report.

**Important current limitation:** KotoBridge currently detects Malie System and inventories likely resource locations, but does not yet extract, rebuild, or create a playable Malie patch. The user supplied the executable and screenshot, not the contents of the game's `data` folder or any LIB/LIBP/LIBU/EXEC resource. We need a sample from the exact edition and an extraction → reinsertion → verification round trip before enabling writes.

See [Malie target notes](docs/malie-kaminoyu.md).

## Run from source

Requires Python 3.10+ and Windows/macOS/Linux with Qt support.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e .
python -m kotobridge
```

Run tests:

```powershell
python -m pip install pytest
python -m pytest -q
```

## License

KotoBridge is MIT-licensed. External tools, models, online translation providers, and commercial game assets remain under their own terms. Do not commit game data, executables, copyrighted scripts, or API keys.
