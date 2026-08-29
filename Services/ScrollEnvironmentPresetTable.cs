using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using Nioh3AffixEditor.Models;

namespace Nioh3AffixEditor.Services;

public sealed class ScrollEnvironmentPresetTable
{
    private const string BuiltInResourceName =
        "Nioh3AffixEditor.Resources.scroll_environment_presets.csv";
    private readonly Dictionary<string, ScrollEnvironmentPreset> _byDisplay;

    private ScrollEnvironmentPresetTable(IReadOnlyList<ScrollEnvironmentPreset> presets)
    {
        Presets = presets;
        Options = presets.Select(item => item.DisplayName).ToList();
        _byDisplay = presets.ToDictionary(
            item => item.DisplayName, item => item, StringComparer.OrdinalIgnoreCase);
    }

    public IReadOnlyList<ScrollEnvironmentPreset> Presets { get; }
    public IReadOnlyList<string> Options { get; }

    public static ScrollEnvironmentPresetTable LoadDefault()
    {
        var overridePath = AppPaths.GetScrollEnvironmentPresetTablePath();
        if (File.Exists(overridePath))
        {
            try
            {
                using var reader = new StreamReader(overridePath, Encoding.UTF8, true);
                return LoadFromCsv(reader);
            }
            catch
            {
                // Fall through to the embedded versioned catalog.
            }
        }

        try
        {
            using var stream = Assembly.GetExecutingAssembly()
                .GetManifestResourceStream(BuiltInResourceName);
            if (stream is null) return Empty();
            using var reader = new StreamReader(stream, Encoding.UTF8, true);
            return LoadFromCsv(reader);
        }
        catch
        {
            return Empty();
        }
    }

    public static ScrollEnvironmentPresetTable Empty()
        => new(Array.Empty<ScrollEnvironmentPreset>());

    public static ScrollEnvironmentPresetTable LoadFromCsv(TextReader reader)
    {
        var result = new List<ScrollEnvironmentPreset>();
        string? line;
        var first = true;
        while ((line = reader.ReadLine()) is not null)
        {
            if (string.IsNullOrWhiteSpace(line) || line.TrimStart().StartsWith('#')) continue;
            var fields = CsvFields.Parse(line);
            if (first && fields.Count > 0
                && fields[0].Equals("name", StringComparison.OrdinalIgnoreCase))
            {
                first = false;
                continue;
            }
            first = false;
            if (fields.Count < 11
                || !TryUInt16(fields[1], out var presetId)
                || !TryUInt16(fields[2], out var presetCopyId)
                || !TryUInt32(fields[3], out var parameterCode)
                || !TryUInt32(fields[4], out var flags)
                || !TryUInt32(fields[5], out var missionVariant)
                || !TryUInt32(fields[6], out var sourceSeed)
                || !TryUInt16(fields[7], out var environmentKey))
            {
                continue;
            }
            var excluded = fields[10].Split(';', StringSplitOptions.RemoveEmptyEntries)
                .Select(field => TryUInt16(field, out var key) ? (ushort?)key : null)
                .Where(key => key.HasValue)
                .Select(key => key!.Value)
                .ToArray();
            var enemyNameHashes = fields.Count > 11
                ? fields[11].Split(';', StringSplitOptions.RemoveEmptyEntries)
                    .Select(field => TryUInt32(field, out var hash) ? (uint?)hash : null)
                    .Where(hash => hash.HasValue)
                    .Select(hash => hash!.Value)
                    .ToArray()
                : Array.Empty<uint>();
            result.Add(new ScrollEnvironmentPreset(
                fields[0].Trim(), presetId, presetCopyId, parameterCode, flags,
                missionVariant, sourceSeed, environmentKey, fields[8].Trim(), fields[9].Trim(),
                excluded, enemyNameHashes));
        }
        return new ScrollEnvironmentPresetTable(result
            .OrderBy(item => item.TerrainKind, StringComparer.OrdinalIgnoreCase)
            .ThenBy(item => item.Enemies, StringComparer.OrdinalIgnoreCase)
            .ToList());
    }

    public bool TryResolve(string? display, out ScrollEnvironmentPreset preset)
    {
        preset = default!;
        return !string.IsNullOrWhiteSpace(display)
            && _byDisplay.TryGetValue(display.Trim(), out preset!);
    }

    private static bool TryUInt16(string text, out ushort value)
    {
        value = 0;
        return TryUInt32(text, out var raw) && raw <= ushort.MaxValue
            && (value = (ushort)raw) == raw;
    }

    private static bool TryUInt32(string text, out uint value)
    {
        var trimmed = text.Trim();
        if (trimmed.StartsWith("0x", StringComparison.OrdinalIgnoreCase))
            return uint.TryParse(trimmed[2..], NumberStyles.HexNumber,
                CultureInfo.InvariantCulture, out value);
        return uint.TryParse(trimmed, NumberStyles.Integer,
            CultureInfo.InvariantCulture, out value);
    }
}
