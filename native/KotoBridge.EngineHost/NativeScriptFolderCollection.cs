using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using KotoBridge.EngineCore.Scripts;

namespace KotoBridge.EngineHost;

internal sealed class NativeScriptFolderCollection : FolderScriptCollection
{
    private readonly string[] _scriptNames;
    private readonly string _format;
    private readonly string _extension;

    public NativeScriptFolderCollection(string folderPath, string extension, string format, string? exactFileName = null)
        : this(folderPath, extension, format, Enumerate(folderPath, extension, exactFileName))
    {
    }

    private NativeScriptFolderCollection(string folderPath, string extension, string format, string[] scriptNames)
        : base(folderPath, extension, format)
    {
        _scriptNames = scriptNames;
        _format = format;
        _extension = extension;
    }

    public override IEnumerable<string> Scripts => _scriptNames;

    public override string GetFilePath(string scriptName)
    {
        if (string.IsNullOrWhiteSpace(scriptName) || Path.IsPathRooted(scriptName))
            throw new InvalidDataException("The engine returned an invalid relative script path.");

        string normalized = scriptName.Replace('\\', Path.DirectorySeparatorChar)
                                      .Replace('/', Path.DirectorySeparatorChar);
        if (normalized.Split(Path.DirectorySeparatorChar).Any(part => part is "." or ".."))
            throw new InvalidDataException("The engine returned a script path outside its game folder.");

        string root = Path.GetFullPath(FolderPath);
        string full = Path.GetFullPath(Path.Combine(root, normalized));
        string prefix = Path.EndsInDirectorySeparator(root) ? root : root + Path.DirectorySeparatorChar;
        StringComparison comparison = OperatingSystem.IsWindows()
            ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal;
        if (!full.StartsWith(prefix, comparison))
            throw new InvalidDataException("The engine returned a script path outside its game folder.");
        return full;
    }

    public override FolderScriptCollection CreateSibling(string folderPath)
    {
        Directory.CreateDirectory(folderPath);
        return new NativeScriptFolderCollection(folderPath, _extension, _format, _scriptNames);
    }

    private static string[] Enumerate(string root, string extension, string? exactFileName)
    {
        root = Path.GetFullPath(root);
        if (!Directory.Exists(root))
            throw new DirectoryNotFoundException(root);

        var options = new EnumerationOptions
        {
            RecurseSubdirectories = true,
            IgnoreInaccessible = true,
            ReturnSpecialDirectories = false,
            AttributesToSkip = FileAttributes.ReparsePoint | FileAttributes.System,
            MaxRecursionDepth = 40
        };

        string[] result = Directory.EnumerateFiles(root, "*", options)
            .Where(path => exactFileName is not null
                ? Path.GetFileName(path).Equals(exactFileName, StringComparison.OrdinalIgnoreCase)
                : Path.GetExtension(path).Equals(extension, StringComparison.OrdinalIgnoreCase))
            .Select(path => Path.GetRelativePath(root, path))
            .Where(path => !Path.IsPathRooted(path) &&
                           !path.Split(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar)
                                .Any(part => part is "." or ".."))
            .OrderBy(path => path, StringComparer.OrdinalIgnoreCase)
            .Take(100_001)
            .ToArray();

        if (result.Length > 100_000)
            throw new InvalidDataException("The selected format matched more than 100,000 scripts. Narrow the selected folder.");
        return result;
    }
}
