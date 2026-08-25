using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;

namespace Nioh3AffixEditor.Services;

public sealed class ItemIdTable
{
    private const string BuiltInResourceName = "Nioh3AffixEditor.Resources.item_id_table.csv";

    private readonly Dictionary<ushort, string> _idToName;
    private readonly Dictionary<string, ushort> _displayToId;

    private ItemIdTable(
        Dictionary<ushort, string> idToName,
        Dictionary<string, ushort> displayToId,
        IReadOnlyList<string> options)
    {
        _idToName = idToName;
        _displayToId = displayToId;
        Options = options;
    }

    public int Count => _idToName.Count;
    public IReadOnlyList<string> Options { get; }

    public static ItemIdTable LoadDefault()
    {
        var overridePath = AppPaths.GetItemIdTablePath();
        if (File.Exists(overridePath))
        {
            try
            {
                using var fs = File.OpenRead(overridePath);
                using var sr = new StreamReader(fs, Encoding.UTF8, detectEncodingFromByteOrderMarks: true);
                return LoadFromCsv(sr);
            }
            catch
            {
                // Fall back to built-in data when a local override is malformed.
            }
        }

        try
        {
            var asm = Assembly.GetExecutingAssembly();
            using var stream = asm.GetManifestResourceStream(BuiltInResourceName);
            if (stream is null)
            {
                return Empty();
            }

            using var sr = new StreamReader(stream, Encoding.UTF8, detectEncodingFromByteOrderMarks: true);
            return LoadFromCsv(sr);
        }
        catch
        {
            return Empty();
        }
    }

    public static ItemIdTable Empty()
        => new(
            new Dictionary<ushort, string>(),
            new Dictionary<string, ushort>(StringComparer.OrdinalIgnoreCase),
            Array.Empty<string>());

    public bool TryGetName(short storedItemId, out string name)
        => _idToName.TryGetValue(unchecked((ushort)storedItemId), out name!);

    public string FormatForDisplay(short storedItemId)
    {
        var unsignedId = unchecked((ushort)storedItemId);
        if (!TryGetName(storedItemId, out var name))
        {
            return unsignedId.ToString(CultureInfo.InvariantCulture);
        }

        return $"{name} ({unsignedId.ToString(CultureInfo.InvariantCulture)})";
    }

    public bool TryResolveToInt16(string? input, out short storedItemId)
    {
        storedItemId = 0;
        if (string.IsNullOrWhiteSpace(input))
        {
            return false;
        }

        var trimmed = input.Trim();
        if (ushort.TryParse(trimmed, NumberStyles.Integer, CultureInfo.InvariantCulture, out var unsignedId))
        {
            storedItemId = unchecked((short)unsignedId);
            return true;
        }

        if (short.TryParse(trimmed, NumberStyles.Integer, CultureInfo.InvariantCulture, out storedItemId))
        {
            return true;
        }

        if (_displayToId.TryGetValue(trimmed, out var fromDisplay))
        {
            storedItemId = unchecked((short)fromDisplay);
            return true;
        }

        if (TryParseTrailingIdInParens(trimmed, out var fromParens))
        {
            storedItemId = unchecked((short)fromParens);
            return true;
        }

        return false;
    }

    private static bool TryParseTrailingIdInParens(string text, out ushort id)
    {
        id = 0;
        var open = text.LastIndexOf('(');
        var close = text.LastIndexOf(')');
        if (open < 0 || close != text.Length - 1 || close <= open)
        {
            return false;
        }

        return ushort.TryParse(
            text.Substring(open + 1, close - open - 1).Trim(),
            NumberStyles.Integer,
            CultureInfo.InvariantCulture,
            out id);
    }

    private static ItemIdTable LoadFromCsv(TextReader reader)
    {
        var idToName = new Dictionary<ushort, string>();
        bool headerConsumed = false;
        string? line;
        while ((line = reader.ReadLine()) is not null)
        {
            if (string.IsNullOrWhiteSpace(line))
            {
                continue;
            }

            var fields = ParseCsvLine(line);
            if (fields.Count < 2)
            {
                continue;
            }

            if (!headerConsumed && fields[0].Trim().Equals("id", StringComparison.OrdinalIgnoreCase))
            {
                headerConsumed = true;
                continue;
            }

            headerConsumed = true;
            if (!ushort.TryParse(fields[0].Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var id))
            {
                continue;
            }

            var name = fields[1].Trim();
            if (name.Length > 0)
            {
                idToName.TryAdd(id, name);
            }
        }

        var displayToId = new Dictionary<string, ushort>(StringComparer.OrdinalIgnoreCase);
        var options = new List<string>(idToName.Count);
        foreach (var pair in idToName.OrderBy(pair => pair.Value, StringComparer.OrdinalIgnoreCase).ThenBy(pair => pair.Key))
        {
            var display = $"{pair.Value} ({pair.Key.ToString(CultureInfo.InvariantCulture)})";
            displayToId[display] = pair.Key;
            options.Add(display);
        }

        return new ItemIdTable(idToName, displayToId, options);
    }

    private static List<string> ParseCsvLine(string line)
    {
        var fields = new List<string>();
        var current = new StringBuilder();
        bool inQuotes = false;

        for (int i = 0; i < line.Length; i++)
        {
            var ch = line[i];
            if (inQuotes)
            {
                if (ch == '"')
                {
                    if (i + 1 < line.Length && line[i + 1] == '"')
                    {
                        current.Append('"');
                        i++;
                    }
                    else
                    {
                        inQuotes = false;
                    }
                }
                else
                {
                    current.Append(ch);
                }

                continue;
            }

            if (ch == ',')
            {
                fields.Add(current.ToString());
                current.Clear();
            }
            else if (ch == '"')
            {
                inQuotes = true;
            }
            else
            {
                current.Append(ch);
            }
        }

        fields.Add(current.ToString());
        return fields;
    }
}
