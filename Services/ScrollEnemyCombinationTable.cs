using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using Nioh3AffixEditor.Models;

namespace Nioh3AffixEditor.Services;

public sealed class ScrollEnemyCombinationTable
{
    private const string BuiltInResourceName =
        "Nioh3AffixEditor.Resources.scroll_enemy_combinations.csv";
    private readonly Dictionary<string, ScrollEnemyCombination> _byDisplay;

    private ScrollEnemyCombinationTable(IReadOnlyList<ScrollEnemyCombination> combinations)
    {
        Combinations = combinations;
        _byDisplay = combinations.ToDictionary(item => item.DisplayName, StringComparer.OrdinalIgnoreCase);
    }

    public IReadOnlyList<ScrollEnemyCombination> Combinations { get; }
    public int Count => Combinations.Count;

    public static ScrollEnemyCombinationTable Empty()
        => new(Array.Empty<ScrollEnemyCombination>());

    public static ScrollEnemyCombinationTable LoadDefault()
    {
        var path = AppPaths.GetScrollEnemyCombinationTablePath();
        if (!File.Exists(path)) TryMaterializeBuiltIn(path);
        if (File.Exists(path))
        {
            try
            {
                using var reader = new StreamReader(path, Encoding.UTF8, true);
                return LoadFromCsv(reader);
            }
            catch
            {
                // Fall back to the embedded, versioned copy.
            }
        }
        using var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(BuiltInResourceName)
            ?? throw new InvalidOperationException("缺少内置绘卷敌人组合表。");
        using var embedded = new StreamReader(stream, Encoding.UTF8, true);
        return LoadFromCsv(embedded);
    }

    public static ScrollEnemyCombinationTable LoadFromCsv(TextReader reader)
    {
        var result = new List<ScrollEnemyCombination>();
        string? line;
        var first = true;
        while ((line = reader.ReadLine()) is not null)
        {
            if (string.IsNullOrWhiteSpace(line)) continue;
            var fields = CsvFields.Parse(line);
            if (first && fields.Count > 0 && fields[0].Equals("seed", StringComparison.OrdinalIgnoreCase))
            {
                first = false;
                continue;
            }
            first = false;
            if (fields.Count < 7 || !TryUInt32(fields[0], out var seed)
                || !TryUInt32(fields[4], out var hash1) || !TryUInt32(fields[5], out var hash2)
                || !TryUInt32(fields[6], out var hash3)) continue;
            result.Add(new ScrollEnemyCombination(seed, fields[1], fields[2], fields[3], hash1, hash2, hash3));
        }
        if (result.Count == 0) throw new InvalidDataException("绘卷敌人组合表为空或格式无效。");
        return new ScrollEnemyCombinationTable(result);
    }

    public IReadOnlyList<string> Search(string? text, int limit = 500)
    {
        if (string.IsNullOrWhiteSpace(text)) return Array.Empty<string>();
        var terms = text.Split(new[] { ' ', '／', '/', '、', ',' }, StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        return Combinations.Select(item => new
            {
                Item = item,
                Names = new[] { item.Enemy1, item.Enemy2, item.Enemy3 }
                    .Where(name => !string.IsNullOrWhiteSpace(name)).ToArray(),
            })
            .Select(candidate => new
            {
                candidate.Item,
                EnemyCount = candidate.Names.Length,
                Positions = terms.Select(term =>
                {
                    var position = Array.FindIndex(candidate.Names, name =>
                        name.Contains(term, StringComparison.OrdinalIgnoreCase));
                    if (position >= 0) return position;
                    return candidate.Item.Seed.ToString("X8", CultureInfo.InvariantCulture)
                        .Contains(term, StringComparison.OrdinalIgnoreCase) ? 3 : -1;
                }).ToArray(),
            })
            .Where(candidate => candidate.Positions.All(position => position >= 0))
            .OrderBy(candidate => candidate.EnemyCount)
            .ThenBy(candidate => string.Join(',', candidate.Positions.Select(position => position.ToString("D2", CultureInfo.InvariantCulture))), StringComparer.Ordinal)
            .ThenBy(candidate => candidate.Item.Seed)
            .Take(limit)
            .Select(candidate => candidate.Item.DisplayName)
            .ToArray();
    }

    public bool TryResolve(string? display, out ScrollEnemyCombination combination)
    {
        combination = default!;
        return !string.IsNullOrWhiteSpace(display) && _byDisplay.TryGetValue(display.Trim(), out combination!);
    }

    private static void TryMaterializeBuiltIn(string path)
    {
        try
        {
            using var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(BuiltInResourceName);
            if (stream is null) return;
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            using var target = new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.None);
            stream.CopyTo(target);
        }
        catch
        {
            // A read-only AppData directory must not prevent startup.
        }
    }

    private static bool TryUInt32(string text, out uint value)
    {
        var trimmed = text.Trim();
        if (trimmed.StartsWith("0x", StringComparison.OrdinalIgnoreCase))
            return uint.TryParse(trimmed[2..], NumberStyles.HexNumber, CultureInfo.InvariantCulture, out value);
        return uint.TryParse(trimmed, NumberStyles.Integer, CultureInfo.InvariantCulture, out value);
    }
}
