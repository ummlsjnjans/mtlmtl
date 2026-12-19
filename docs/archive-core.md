# KotoBridge ArchiveCore

ArchiveCore is KotoBridge's internal archive-provider registry. Providers are called directly by the KotoBridge process; the application does not launch a separate archive program, GUI, or command-window helper.

## Current providers

| Format | Implementation | Supported operations | Writer status |
|---|---|---|---|
| ZIP / ZIP64 | Rust extension through PyO3; Python fallback for source-only installs | Validated listing and selected-entry extraction | Read-only |
| Standard XP3 | Existing KotoBridge XP3 reader | Listing, selected extraction; KAG script adapter can rebuild supported standard XP3 projects | Existing KAG writer only |
| Plain Malie LIB / LIBU | Existing KotoBridge Malie readers | Listing, selected entry reads, recursive directory traversal | Existing validated Malie writer |
| Profile-validated encrypted Malie LIBP / LIBU | Existing Malie-specific reader and title profile | Malie adapter operations after profile validation | Existing profile-specific writer |

The Rust module currently accelerates ZIP/ZIP64 only. Existing KotoBridge readers remain the authority for XP3 and Malie formats, so they do not need to be wrapped in another process or copied into Rust just to use them.

## Safety and behavior

- Unknown archive formats are rejected with their first header bytes; a filename extension by itself never establishes a format.
- Archive entry paths are validated before extraction. Absolute paths, drive prefixes, traversal components, duplicate case-insensitive paths, and symbolic-link traversal are rejected.
- Entry listing and extraction have explicit entry-count and expanded-size limits.
- Extraction writes only selected entries to a new or empty destination. The destination is checked for a symbolic link before path canonicalization, and original archive files are not modified.
- A reader being available does not automatically enable rebuilding. Writers remain format-specific and must pass extraction/rebuild/reopen checks before patch export is enabled.

## Adding a provider

A new provider should implement a narrow contract:

1. Identify the format from a signature and validated header, not the extension alone.
2. List internal paths and declared sizes without expanding the whole archive.
3. Read selected entries with bounded streaming decompression.
4. Validate paths, entry counts, offsets, nesting, checksums, and expanded sizes.
5. Add synthetic fixtures for valid, truncated, malformed, duplicate-path, and traversal cases.
6. Add a writer only after the format can be rebuilt and reopened with every changed entry byte-verified.

GARbro is used as an upstream format-research reference only. Its reader runtime and GUI are not bundled or invoked. The reference inventory is metadata; it is not evidence that a corresponding KotoBridge provider exists.

## Malie VM parsing boundary

The Malie VM reader resolves bytecode string offsets only within the declared VM_DATA section. It rejects out-of-range offsets and strings without an in-region UTF-16 terminator; it does not scan into VM_CODE or the trailing dialogue string table. This validation applies to the already-supported VM layout and does not claim compatibility with other EXEC variants.

## Current limitation

The Rust ZIP provider and the existing XP3/LIB/LIBU readers are the initial registry. Common proprietary containers such as .dat, .arc, .pak, .rpa, and .ypf are not automatically supported just because a source reference or extension hint exists. They need their own KotoBridge implementation and fixture tests.

In particular, the exact data1.dat / data5.dat Malie containers which produced the earlier system/exec.dat parser error are not yet identified by ArchiveCore. ArchiveCore can only parse a container after its outer format has a validated provider; the Malie VM parser then separately validates the extracted EXEC payload.
