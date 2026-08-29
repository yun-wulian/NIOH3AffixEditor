using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using Nioh3AffixEditor.Models;

namespace Nioh3AffixEditor.Services;

public sealed class ScrollRulePresetTable
{
    private const string BuiltInResourceName = "Nioh3AffixEditor.Resources.scroll_rule_presets.csv";
    private readonly IReadOnlyList<ScrollRulePreset> _presets;
    private readonly Dictionary<string, ScrollRulePreset> _byDisplay;

    private ScrollRulePresetTable(IReadOnlyList<ScrollRulePreset> presets)
    {
        _presets = presets;
        _byDisplay = presets
            .GroupBy(p => p.DisplayName, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => g.First(), StringComparer.OrdinalIgnoreCase);
        Options = presets.Select(p => p.DisplayName).ToList();
    }

    public IReadOnlyList<string> Options { get; }
    public IReadOnlyList<ScrollRulePreset> Presets => _presets;

    public static ScrollRulePresetTable LoadDefault()
    {
        var overridePath = AppPaths.GetScrollRulePresetTablePath();
        if (File.Exists(overridePath))
        {
            try
            {
                using var fs = File.OpenRead(overridePath);
                using var sr = new StreamReader(fs, Encoding.UTF8, true);
                return LoadFromCsv(sr);
            }
            catch
            {
                // Fall back to the embedded, versioned table.
            }
        }

        try
        {
            using var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(BuiltInResourceName);
            if (stream is null) return Empty();
            using var reader = new StreamReader(stream, Encoding.UTF8, true);
            return LoadFromCsv(reader);
        }
        catch
        {
            return Empty();
        }
    }

    public static ScrollRulePresetTable Empty() => new(Array.Empty<ScrollRulePreset>());

    public static ScrollRulePresetTable LoadFromCsv(TextReader reader)
    {
        var presets = new List<ScrollRulePreset>();
        string? line;
        var first = true;
        while ((line = reader.ReadLine()) is not null)
        {
            if (string.IsNullOrWhiteSpace(line) || line.TrimStart().StartsWith('#')) continue;
            var fields = ParseCsvLine(line);
            if (first && fields.Count > 0 && fields[0].Trim().Equals("name", StringComparison.OrdinalIgnoreCase))
            {
                first = false;
                continue;
            }
            first = false;
            if (fields.Count < 10) continue;
            if (!TryParseUInt16(fields[1], out var presetId)
                || !TryParseUInt16(fields[2], out var copyId)
                || !TryParseUInt32(fields[3], out var parameterCode)
                || !TryParseUInt32(fields[4], out var flags)
                || !TryParseUInt32(fields[5], out var missionVariant)
                || !TryParseUInt32(fields[6], out var terrainCode))
            {
                continue;
            }

            var name = fields[0].Trim();
            if (name.Length == 0) continue;
            presets.Add(new ScrollRulePreset(
                name, presetId, copyId, parameterCode, flags, missionVariant, terrainCode,
                fields[7].Trim(), fields[8].Trim(), fields[9].Trim()));
        }

        return new ScrollRulePresetTable(presets
            .OrderBy(p => p.Name, StringComparer.OrdinalIgnoreCase)
            .ThenBy(p => p.PresetId)
            .ToList());
    }

    public bool TryResolve(string? display, out ScrollRulePreset preset)
    {
        preset = default!;
        return !string.IsNullOrWhiteSpace(display) && _byDisplay.TryGetValue(display.Trim(), out preset!);
    }

    public ScrollRulePreset? FindExact(
        ushort presetId,
        ushort copyId,
        uint parameterCode,
        uint flags,
        uint missionVariant,
        uint terrainCode)
        => _presets.FirstOrDefault(p => p.PresetId == presetId
            && p.PresetCopyId == copyId
            && p.ParameterCode == parameterCode
            && p.Flags == flags
            && p.MissionVariant == missionVariant
            && p.TerrainCode == terrainCode);

    public ScrollRulePreset? FindByPresetId(ushort presetId)
        => _presets.FirstOrDefault(p => p.PresetId == presetId);

    private static bool TryParseUInt16(string text, out ushort value)
    {
        value = 0;
        if (!TryParseUInt32(text, out var raw) || raw > ushort.MaxValue) return false;
        value = (ushort)raw;
        return true;
    }

    private static bool TryParseUInt32(string text, out uint value)
    {
        var trimmed = text.Trim();
        if (trimmed.StartsWith("0x", StringComparison.OrdinalIgnoreCase))
            return uint.TryParse(trimmed[2..], NumberStyles.HexNumber, CultureInfo.InvariantCulture, out value);
        return uint.TryParse(trimmed, NumberStyles.Integer, CultureInfo.InvariantCulture, out value);
    }

    private static List<string> ParseCsvLine(string line)
    {
        var fields = new List<string>();
        var sb = new StringBuilder();
        var quoted = false;
        for (var i = 0; i < line.Length; i++)
        {
            var ch = line[i];
            if (quoted && ch == '"' && i + 1 < line.Length && line[i + 1] == '"')
            {
                sb.Append('"');
                i++;
            }
            else if (ch == '"') quoted = !quoted;
            else if (ch == ',' && !quoted)
            {
                fields.Add(sb.ToString());
                sb.Clear();
            }
            else sb.Append(ch);
        }
        fields.Add(sb.ToString());
        return fields;
    }
}
