using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using Nioh3AffixEditor.Models;

namespace Nioh3AffixEditor.Services;

public sealed class ScrollRuleVariantTable
{
    private const string BuiltInResourceName = "Nioh3AffixEditor.Resources.scroll_rule_variants.csv";
    private readonly Dictionary<string, ScrollRuleVariant> _byDisplay;

    private ScrollRuleVariantTable(IReadOnlyList<ScrollRuleVariant> variants)
    {
        Variants = variants;
        _byDisplay = variants
            .GroupBy(item => item.Display, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(group => group.Key, group => group.First(), StringComparer.OrdinalIgnoreCase);
        Options = variants.Where(item => item.Selectable).Select(item => item.Display).ToList();
    }

    public IReadOnlyList<ScrollRuleVariant> Variants { get; }
    public IReadOnlyList<string> Options { get; }

    public static ScrollRuleVariantTable LoadDefault()
    {
        var overridePath = AppPaths.GetScrollRuleVariantTablePath();
        if (File.Exists(overridePath))
        {
            try
            {
                using var reader = new StreamReader(overridePath, Encoding.UTF8, true);
                return LoadFromCsv(reader);
            }
            catch
            {
                // Fall through to the embedded versioned table.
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

    public static ScrollRuleVariantTable Empty() => new(Array.Empty<ScrollRuleVariant>());

    public static ScrollRuleVariantTable LoadFromCsv(TextReader reader)
    {
        var result = new List<ScrollRuleVariant>();
        string? line;
        var first = true;
        while ((line = reader.ReadLine()) is not null)
        {
            if (string.IsNullOrWhiteSpace(line) || line.TrimStart().StartsWith('#')) continue;
            var fields = CsvFields.Parse(line);
            if (first && fields.Count > 0 && fields[0].Equals("family", StringComparison.OrdinalIgnoreCase))
            {
                first = false;
                continue;
            }
            first = false;
            if (fields.Count < 12
                || !TryUInt16(fields[4], out var ruleId)
                || !TryUInt16(fields[5], out var selectionKey)
                || !float.TryParse(fields[8], NumberStyles.Float, CultureInfo.InvariantCulture, out var rankDelta)
                || !bool.TryParse(fields[11], out var selectable))
            {
                continue;
            }
            result.Add(new ScrollRuleVariant(
                fields[0].Trim(), fields[1].Trim(), fields[2].Trim(), fields[3].Trim(),
                ruleId, selectionKey, rankDelta, selectable));
        }
        return new ScrollRuleVariantTable(result
            .OrderBy(item => item.Family, StringComparer.OrdinalIgnoreCase)
            .ThenBy(item => item.Target, StringComparer.OrdinalIgnoreCase)
            .ThenBy(item => item.Tier, StringComparer.OrdinalIgnoreCase)
            .ToList());
    }

    public bool TryResolve(string? display, out ScrollRuleVariant variant)
    {
        variant = default!;
        return !string.IsNullOrWhiteSpace(display)
            && _byDisplay.TryGetValue(display.Trim(), out variant!);
    }

    public IReadOnlyList<string> GetOptions(IReadOnlySet<ushort> selectionKeys)
        => Variants.Where(item => item.Selectable && selectionKeys.Contains(item.SelectionKey))
            .Select(item => item.Display)
            .ToArray();

    private static bool TryUInt16(string text, out ushort value)
    {
        var trimmed = text.Trim();
        if (trimmed.StartsWith("0x", StringComparison.OrdinalIgnoreCase))
            return ushort.TryParse(trimmed[2..], NumberStyles.HexNumber, CultureInfo.InvariantCulture, out value);
        return ushort.TryParse(trimmed, NumberStyles.Integer, CultureInfo.InvariantCulture, out value);
    }
}

internal static class CsvFields
{
    public static List<string> Parse(string line)
    {
        var fields = new List<string>();
        var builder = new StringBuilder();
        var quoted = false;
        for (var index = 0; index < line.Length; index++)
        {
            var ch = line[index];
            if (quoted && ch == '"' && index + 1 < line.Length && line[index + 1] == '"')
            {
                builder.Append('"');
                index++;
            }
            else if (ch == '"') quoted = !quoted;
            else if (ch == ',' && !quoted)
            {
                fields.Add(builder.ToString());
                builder.Clear();
            }
            else builder.Append(ch);
        }
        fields.Add(builder.ToString());
        return fields;
    }
}
