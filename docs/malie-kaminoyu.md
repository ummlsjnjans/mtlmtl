# Malie System / probable Kami no Yu target

## Static identification

The supplied \`malie.exe\` was inspected as data only; it was not executed. The PE inspector reports:

- PE32, x86.
- Imported DLLs include \`kDays.dll\`.
- Embedded string: \`Malie System\`.
- Detection confidence: \`very-high\`.

The game folder shown in the screenshot is named \`Kaminoyu\`, which suggests *Kami no Yu*. This is a probable title identification from the folder name, not a title string extracted from the game resources.

## External format research

- [raavqs/malie-tool](https://github.com/raavqs/malie-tool) advertises LIB, LIBP and LIBU archive inspection/extraction/repacking and EXEC text import/export. Its README includes Kami no Yu among expected compatibility targets but explicitly says the list is not a complete test report. KotoBridge does not bundle this executable.
- [sechsKatze/Malie-EXEC-Binary-Text-Tool](https://github.com/sechsKatze/Malie-EXEC-Binary-Text-Tool) documents exporting \`exec.dat\` to UTF-16LE JSON and fixed-capacity in-place text replacement. It is an MIT-licensed research reference, not yet a safe general-purpose English patch writer.
- [GARbro](https://github.com/morkt/GARbro) provides another independent reference for Malie archive layout/profile research.

## Why extraction is not enabled yet

Only \`malie.exe\` and a screenshot were supplied. The screenshot shows a \`data\` directory, but its contents are not included. No LIB/LIBP/LIBU archive or loose EXEC file has been inspected. The 338 MB \`MED-120201(B12-09).bin\` shown beside a matching \`.cue\` appears to be disc-image media and is not treated as a Malie script archive by the detector.

KotoBridge therefore only identifies the engine and inventories likely paths. It does not extract, translate, rebuild, or install a playable Malie patch yet.

## Required validation before patch support

1. Inspect a copy of the game's actual \`data\` folder and identify the archive(s) and EXEC/script resource(s).
2. Determine the exact edition/profile and text encoding.
3. Extract strings with stable entry IDs and retain the original non-text data.
4. Reinsert unchanged strings and verify byte-identical output where the format permits it.
5. Replace one short test string, rebuild, and verify in a copied game folder.
6. Only then enable Malie patch export and installable patch generation.

Do not modify the user's original game files during investigation.
