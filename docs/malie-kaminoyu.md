# Malie System / probable Kami no Yu target

## Static identification

The supplied `malie.exe` was inspected as data only; it was not executed. The PE inspector reports:

- PE32, x86.
- Imported DLLs include `kDays.dll`.
- Embedded string: `Malie System`.
- Detection confidence: `very-high`.

The surrounding folder shown in File Explorer is named `Kaminoyu`, suggesting *Kami no Yu*. This is a probable title identification from the folder name, not a title string extracted from the game resources.

## Native KotoBridge implementation

KotoBridge now includes a native Malie VM parser/rebuilder ported from the MIT-licensed [Gertram/MalieScriptEditor MSELib](https://github.com/Gertram/MalieScriptEditor). The integrated source lives at `native/KotoBridge.EngineCore/Malie/MseLib/`; its MIT notice is preserved beside the source. It is compiled into KotoBridge's existing EngineCore and called by the internal EngineHost. Users do not install or launch another Malie tool.

The first adapter stage supports **loose EXEC files** found at common game paths such as `data/system/exec.dat` and `data/exec.dat`. It extracts:
- dialogue/narration lines, with chapter and speaker context where the parser can identify them;
- character names;
- choice strings.

Control labels and chapter metadata are not offered as translation rows. Each entry records a stable file/kind/index locator. The normal KotoBridge editor, translation providers, glossary, placeholder protection, project save, and delta patch builder are used.

### Safety gates

1. The host parses the source EXEC and saves it without edits. Extraction is refused unless the bytes match exactly.
2. Reinsertion verifies every row's source text, row kind, index, and name/choice role against the current original.
3. The rebuilt EXEC is parsed again and must save back to the exact rebuilt bytes before it can be staged.
4. The adapter stages only the EXEC files containing changed rows. The original game is not modified during extraction or patch creation.
5. The existing KotoBridge patch builder checks that only changed regular files are packaged; its installer verifies original hashes and creates backups.

This is a parser/format compatibility gate, not proof that a particular game's executable will load a translated result. The user's exact game edition still needs an in-game test.

## Current archive boundary

Malie games may store scripts inside archives:
- plain `LIB` archives;
- Unicode-name `LIBU` archives;
- encrypted `LIBP` archives.

KotoBridge's current Malie adapter does **not** unpack or rebuild these containers yet. Encrypted LIBP uses game-specific Camellia/CFI key schemes and data profiles; no scheme is guessed. If no loose EXEC is found, KotoBridge inventories candidate archives and reports that archive support is not enabled, rather than silently generating an incomplete patch.

The screenshot also showed a 338 MB `MED-120201(B12-09).bin` and matching `.cue`; this appears to be disc-image media and is not treated as a Malie script archive.

## Research references

- [Gertram/MalieScriptEditor](https://github.com/Gertram/MalieScriptEditor): MIT-licensed Malie VM parser/rebuilder. Its upstream tests include byte-identical save checks on its own test EXEC sample. KotoBridge preserves the upstream license and notice.
- [morkt/GARbro Malie archive parser](https://github.com/morkt/GARbro/tree/master/ArcFormats/Malie): MIT-licensed format reference for LIB, LIBU, LIBP, nested records, and archive encryption scheme structure. KotoBridge has not integrated this archive code yet.
- [sechsKatze/Malie-EXEC-Binary-Text-Tool](https://github.com/sechsKatze/Malie-EXEC-Binary-Text-Tool): MIT reference for fixed-size UTF-16LE EXEC string slots. It is not used as KotoBridge's writer because its in-place length limit is unsuitable for general English localization.
- [raavqs/malie-tool](https://github.com/raavqs/malie-tool): a separate release binary advertises LIB/LIBP/LIBU handling. KotoBridge does not bundle or invoke it.

## What is still needed for this exact game

The game's actual `data` directory, loose EXEC, and archive files were not included with the earlier executable/screenshot. The exact edition and storage layout therefore remain unverified. To finish *Kami no Yu* support, KotoBridge needs a copy of the game's own relevant data resources so we can:
1. determine whether EXEC is loose or inside a LIB/LIBU/LIBP archive;
2. validate the VM parser against the exact EXEC version;
3. identify the matching LIBP encryption scheme if the script is packed;
4. run an extraction → no-change rebuild → one-string translation → rebuild test;
5. verify the translated game in a copied game folder.

Do not replace any original archive or executable during investigation.
