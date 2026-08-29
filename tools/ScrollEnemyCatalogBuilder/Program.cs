using System.Diagnostics;
using System.Globalization;
using System.Text;
using System.Text.Json;
using Nioh3AffixEditor.Services;

var options = Options.Parse(args);
Directory.CreateDirectory(options.WorkDirectory);

var decoder = ScrollEnemySeedDecoder.LoadDefault();
var chunks = Chunk.Create(options.Start, options.End, options.ChunkSize).ToArray();
var pending = chunks.Where(chunk => !File.Exists(chunk.Path(options.WorkDirectory))).ToArray();
var completed = chunks.Length - pending.Length;
var stopwatch = Stopwatch.StartNew();
var gate = new object();

Console.WriteLine($"range=0x{options.Start:X8}..0x{options.End:X8} chunks={chunks.Length} pending={pending.Length} workers={options.Workers}");
Parallel.ForEach(
    pending,
    new ParallelOptions { MaxDegreeOfParallelism = options.Workers },
    chunk =>
    {
        var unique = new Dictionary<DisplayKey, uint>();
        for (var seed = chunk.Start; seed < chunk.End; seed++)
        {
            if (!decoder.TryDecodeDisplayedNameHashes(seed, options.Category, out var hashes)
                || hashes.Length == 0)
                continue;
            var key = DisplayKey.From(hashes);
            if (!unique.TryGetValue(key, out var current) || seed < current) unique[key] = seed;
        }
        var rows = unique.Select(pair => new CatalogRow(pair.Value, pair.Key.A, pair.Key.B, pair.Key.C))
            .OrderBy(row => row.Seed)
            .ToArray();
        var target = chunk.Path(options.WorkDirectory);
        var temporary = target + ".tmp";
        File.WriteAllText(temporary, JsonSerializer.Serialize(rows));
        File.Move(temporary, target, true);
        lock (gate)
        {
            completed++;
            var scanned = pending.Take(completed - (chunks.Length - pending.Length))
                .Aggregate(0UL, (sum, item) => sum + item.End - item.Start);
            var rate = scanned / Math.Max(stopwatch.Elapsed.TotalSeconds, 0.001);
            Console.WriteLine($"chunk {completed}/{chunks.Length} 0x{chunk.Start:X8}..0x{chunk.End:X8} unique={rows.Length} rate={rate:N0}/s");
        }
    });

var catalog = new Dictionary<DisplayKey, uint>();
foreach (var chunk in chunks)
{
    var rows = JsonSerializer.Deserialize<CatalogRow[]>(File.ReadAllText(chunk.Path(options.WorkDirectory))) ?? [];
    foreach (var row in rows)
    {
        var key = new DisplayKey(row.Hash1, row.Hash2, row.Hash3);
        if (!catalog.TryGetValue(key, out var current) || row.Seed < current) catalog[key] = row.Seed;
    }
}

var ordered = catalog.Select(pair => new CatalogRow(pair.Value, pair.Key.A, pair.Key.B, pair.Key.C))
    .OrderBy(row => row.Hash1).ThenBy(row => row.Hash2).ThenBy(row => row.Hash3)
    .ToArray();
Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(options.Output))!);
using (var writer = new StreamWriter(options.Output, false, new UTF8Encoding(true)))
{
    writer.WriteLine("seed,hash1,hash2,hash3");
    foreach (var row in ordered)
        writer.WriteLine($"0x{row.Seed:X8},0x{row.Hash1:X8},0x{row.Hash2:X8},0x{row.Hash3:X8}");
}
var audit = new
{
    start = $"0x{options.Start:X8}", end_exclusive = $"0x{options.End:X8}",
    options.Category, options.ChunkSize, options.Workers,
    scanned = (ulong)options.End - options.Start,
    combinations = ordered.Length,
    elapsed_seconds = stopwatch.Elapsed.TotalSeconds,
    generated_utc = DateTimeOffset.UtcNow
};
File.WriteAllText(Path.ChangeExtension(options.Output, ".audit.json"),
    JsonSerializer.Serialize(audit, new JsonSerializerOptions { WriteIndented = true }));
Console.WriteLine($"catalog={options.Output} combinations={ordered.Length} elapsed={stopwatch.Elapsed}");

readonly record struct DisplayKey(uint A, uint B, uint C)
{
    public static DisplayKey From(uint[] values) => new(
        values.ElementAtOrDefault(0), values.ElementAtOrDefault(1), values.ElementAtOrDefault(2));
}
readonly record struct CatalogRow(uint Seed, uint Hash1, uint Hash2, uint Hash3);
readonly record struct Chunk(int Index, uint Start, uint End)
{
    public string Path(string directory) => System.IO.Path.Combine(directory, $"chunk_{Index:D5}_{Start:X8}_{End:X8}.json");
    public static IEnumerable<Chunk> Create(uint start, uint end, uint size)
    {
        var index = 0;
        for (var cursor = start; cursor < end; index++)
        {
            var next = (uint)Math.Min((ulong)end, (ulong)cursor + size);
            yield return new Chunk(index, cursor, next);
            cursor = next;
        }
    }
}
sealed record Options(uint Start, uint End, uint ChunkSize, int Workers, int Category, string Output, string WorkDirectory)
{
    public static Options Parse(string[] args)
    {
        var values = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        for (var index = 0; index < args.Length; index += 2)
        {
            if (index + 1 >= args.Length || !args[index].StartsWith("--")) throw new ArgumentException("参数必须是 --name value。");
            values[args[index][2..]] = args[index + 1];
        }
        uint Number(string name, uint fallback) => values.TryGetValue(name, out var text)
            ? text.StartsWith("0x", StringComparison.OrdinalIgnoreCase)
                ? uint.Parse(text[2..], NumberStyles.HexNumber, CultureInfo.InvariantCulture)
                : uint.Parse(text, CultureInfo.InvariantCulture)
            : fallback;
        var start = Number("start", 0);
        const uint seedLimit = 0x10000000;
        var end = Number("end", seedLimit);
        var chunk = Number("chunk-size", 1_000_000);
        if (end > seedLimit || start >= end || chunk == 0) throw new ArgumentOutOfRangeException(nameof(args), "种子范围无效。");
        return new Options(start, end, chunk,
            (int)Number("workers", (uint)Math.Max(1, Environment.ProcessorCount - 1)),
            (int)Number("category", 3),
            values.GetValueOrDefault("out", "tools/generated/scroll_enemy_combinations.csv"),
            values.GetValueOrDefault("work-dir", "tools/generated/scroll_enemy_catalog_chunks"));
    }
}
