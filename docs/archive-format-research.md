# Archive format research references

This page documents upstream format research used to decide which KotoBridge archive providers to implement.

The reference data was derived from module names, signatures, and format labels in the MIT-licensed [morkt/GARbro](https://github.com/morkt/GARbro) source tree. KotoBridge does **not** bundle or execute GARbro's archive readers, desktop interface, or helper programs.

## What's indexed

- Source-module names and upstream source URLs for 415 Arc*-named files from the upstream ArcFormats project.
- Header signatures transcribed from selected readers, including XP3, Malie LIB/LIBU, Ren'Py RPA, YU-RIS YPF, Nitro+ NPA, AliceSoft AFAH, CatSystem CsPack, and BGI/Ethornell Pack/BURI.
- Extension hints for shared extensions such as .dat, .arc, and .pak. These are ambiguous hints only.
- A bounded folder scanner that does not follow symlinks and reads at most 64 header bytes per file.

A module count is not a count of formats implemented by KotoBridge, nor proof that each source module is registered as an active reader.

## Runtime boundary

The format-research index does not parse archive directories, decrypt or decompress payloads, extract content, or modify game files. Runtime support is implemented separately in src/kotobridge/archive_core.py and its format-specific providers.

A matching signature is only a candidate. Full archive opening and extraction must pass ArchiveCore's structural validation and safety limits. A proprietary .dat file is never treated as supported just because its extension appears in the index.

## Attribution

GARbro is written by morkt and distributed under the MIT License. See [the upstream license](../licenses/GARBRO-LICENSE.txt), [the general source notice](../licenses/GARBRO-NOTICE.md), and [the Malie format-reference notice](../licenses/GARBRO-MALIE-REFERENCE-NOTICE.md).
