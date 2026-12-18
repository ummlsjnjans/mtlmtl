# Malie System / probable Kami no Yu target

## Static identification

The supplied `malie.exe` was inspected as data only; it was not executed. The PE inspector reports:

- PE32, x86.
- Imported DLLs include `kDays.dll`.
- Embedded string: `Malie System`.
- Detection confidence: `very-high`.

The surrounding folder shown in File Explorer is named `Kaminoyu`, suggesting *Kami no Yu*. This is a probable title identification from the folder name, not a title string extracted from the game resources.

## Native KotoBridge implementation

KotoBridge includes a native Malie VM parser/rebuilder ported from the MIT-licensed [Gertram/MalieScriptEditor MSELib](https://github.com/Gertram/MalieScriptEditor). The integrated source lives at `native/KotoBridge.EngineCore/Malie/MseLib/`; its MIT notice is preserved beside the source. It is compiled into KotoBridge's existing EngineCore and called by the internal EngineHost. Users do not install or launch another Malie tool.

The adapter currently extracts EXEC scripts from:
It scans nested `data/` resources without assuming that every `.dat` or `.bin` file is a Malie archive. Known plain `LIB\0` and `LIBU` signatures are checked under `.dat`, `.lib`, `.libu`, `.bin`, `.pak`, `.arc`, `.pac` and `.pck` names; unknown signatures are left untouched. Numbered archive entries such as `exec1.dat` and `exec_01.dat` are also recognized. If extraction finds no supported script, the diagnostic lists likely container paths, sizes and the first 16 bytes so a game-specific layout can be identified without modifying the files.

- loose resources such as `data/system/exec.dat` and `data/exec.dat`;
- nested EXEC entries inside unencrypted `LIB` archives;
- nested EXEC entries inside Unicode-name `LIBU` archives.

The detector searches below the game's `data/` directory as well as common root locations. The recursive inventory is bounded to 32 directory levels and 100,000 files and does not follow symlinks.

It extracts dialogue/narration, chapter and speaker context where available, character names, and choice strings. VM labels/control metadata are skipped. Each translation row gets a stable resource/archive-entry/kind/index locator. The regular KotoBridge translation editor, providers, glossary, placeholder protection, project storage and patch builder are used.

### Archive handling and export validation

The Python-native archive reader understands the plain LIB index (0x30-byte records) and LIBU index (0x50-byte Unicode-name records), including nested directory entries. It checks archive size, entry count, nesting depth, names, case-insensitive duplicate paths, offsets, sizes and path safety.

The writer rebuilds only the containing archive when an EXEC inside it changes. It recalculates entry offsets and sizes and preserves original payload ordering, unindexed gaps/padding and unchanged resource bytes. The writer creates a unique temporary file, flushes it, reopens it through the archive reader, verifies the directory tree and replacement entries, and then moves the validated file into a new output path. It refuses to overwrite an existing output file.

**Encrypted `LIBP` is not supported yet.** KotoBridge refuses archives with a clear `LIBP` marker or an explicit `.libp` suffix, and it refuses unrecognized `.lib` containers rather than treating them as ordinary assets. Some Malie archives use generic `.dat` names and encrypted headers; without a verified key/profile, those opaque files cannot reliably be identified as LIBP. A generic encrypted `.dat` may therefore remain unclassified. KotoBridge does not decrypt, rebuild or claim complete support for those files.

### Safety gates

1. The host parses a source EXEC and saves it without edits. Extraction is refused unless the bytes match exactly.
2. Reinsertion verifies every row's source text, row kind, index, and name/choice role against the current EXEC.
3. The rebuilt EXEC is parsed again and must save back to the exact rebuilt bytes before staging.
4. The archive reader validates the container tree; the writer stages a new archive and verifies the rebuilt file before exposing it to the patch builder.
5. The original game folder is not modified during extraction or patch creation. KotoBridge's patch builder packages only the changed loose EXEC or containing archive, and the installer checks the original hash and backs it up.

These checks verify parser and container consistency; they do not prove that a specific game edition accepts a translated result. The exact user's game still needs a real archive round-trip and in-game test.

## Research references

- [Gertram/MalieScriptEditor](https://github.com/Gertram/MalieScriptEditor): MIT-licensed Malie VM parser/rebuilder. Its upstream tests include byte-identical save checks on its own test EXEC sample. KotoBridge preserves its license and notice.
- [morkt/GARbro Malie archive readers](https://github.com/morkt/GARbro/tree/master/ArcFormats/Malie): MIT-licensed format reference for LIB, LIBU, LIBP, nested records and encryption schemes. KotoBridge's plain LIB/LIBU reader/writer is a separate KotoBridge implementation based on the documented layout; it does not bundle GARbro.
- [sechsKatze/Malie-EXEC-Binary-Text-Tool](https://github.com/sechsKatze/Malie-EXEC-Binary-Text-Tool): MIT reference for fixed-size UTF-16LE EXEC string slots. It is not used as KotoBridge's writer because its in-place length limit is unsuitable for general English localization.
- [raavqs/malie-tool](https://github.com/raavqs/malie-tool): separate release binary that advertises LIB/LIBP/LIBU handling. KotoBridge does not bundle or invoke it.

## What is still needed for this exact game

The actual `data` directory and archives for the earlier *Kaminoyu* screenshot were not included with the executable. The exact edition and storage layout therefore remain unverified. To finish this title specifically, KotoBridge needs the game's relevant resource files so we can:
1. identify its loose and archived EXEC resources and determine whether any generic-name encrypted `.dat` archives contain scripts;
2. test unencrypted LIB/LIBU extraction and a no-change archive rebuild against the exact edition;
3. identify and verify the matching LIBP Camellia/CFI profile if encrypted archives are used;
4. run an extraction → one-string translation → EXEC rebuild → archive rebuild test;
5. verify the translated game in a copied game folder.

Do not replace any original archive or executable during investigation.
