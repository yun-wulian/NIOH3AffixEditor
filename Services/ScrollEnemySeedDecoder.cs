using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;

namespace Nioh3AffixEditor.Services;

/// <summary>
/// Offline reproduction of the group-1 enemy decisions made by
/// Nioh3.exe+0x1029440. All lookup data is embedded from game archives.
/// </summary>
public sealed class ScrollEnemySeedDecoder
{
    private const string BuiltInResourceName =
        "Nioh3AffixEditor.Resources.scroll_enemy_tables.csv";
    private const uint Multiplier = 0x10DCD;
    private const uint SeedMask = 0x0FFFFFFF;

    private sealed record Candidate(
        uint EnemyId,
        uint NameHash,
        uint EnemyClass,
        float Cost,
        ushort RestrictionBits,
        byte CategoryMask,
        byte RelationGroup,
        byte SubtypeRequirement,
        byte Kind,
        byte EnvironmentLink);

    private readonly Candidate[] _candidates;
    private readonly byte[][] _lowRows;
    private readonly byte[][] _highRows;

    private ScrollEnemySeedDecoder(
        IReadOnlyList<Candidate> candidates,
        IReadOnlyList<byte[]> lowRows,
        IReadOnlyList<byte[]> highRows)
    {
        _candidates = candidates.ToArray();
        _lowRows = lowRows.ToArray();
        _highRows = highRows.ToArray();
    }

    public static ScrollEnemySeedDecoder LoadDefault()
    {
        using var stream = Assembly.GetExecutingAssembly()
            .GetManifestResourceStream(BuiltInResourceName)
            ?? throw new InvalidOperationException("缺少内置绘卷敌人生成表。");
        using var reader = new StreamReader(stream, Encoding.UTF8, true);
        return LoadFromCsv(reader);
    }

    public static ScrollEnemySeedDecoder LoadFromCsv(TextReader reader)
    {
        var candidates = new List<Candidate>();
        var low = new List<byte[]>();
        var high = new List<byte[]>();
        string? line;
        var first = true;
        while ((line = reader.ReadLine()) is not null)
        {
            if (string.IsNullOrWhiteSpace(line) || line.TrimStart().StartsWith('#')) continue;
            var fields = CsvFields.Parse(line);
            if (first && fields.Count > 0 && fields[0].Equals("type", StringComparison.OrdinalIgnoreCase))
            {
                first = false;
                continue;
            }
            first = false;
            if (fields.Count < 14) continue;
            switch (fields[0].Trim())
            {
                case "candidate" when TryUInt32(fields[2], out var enemyId)
                    && TryUInt32(fields[3], out var nameHash)
                    && TryUInt32(fields[4], out var enemyClass)
                    && float.TryParse(fields[6], NumberStyles.Float, CultureInfo.InvariantCulture, out var cost)
                    && TryUInt16(fields[7], out var restrictions)
                    && byte.TryParse(fields[8], NumberStyles.Integer, CultureInfo.InvariantCulture, out var categoryMask)
                    && byte.TryParse(fields[9], NumberStyles.Integer, CultureInfo.InvariantCulture, out var relationGroup)
                    && byte.TryParse(fields[10], NumberStyles.Integer, CultureInfo.InvariantCulture, out var subtype)
                    && byte.TryParse(fields[11], NumberStyles.Integer, CultureInfo.InvariantCulture, out var kind)
                    && byte.TryParse(fields[12], NumberStyles.Integer, CultureInfo.InvariantCulture, out var link):
                    candidates.Add(new Candidate(enemyId, nameHash, enemyClass, cost, restrictions,
                        categoryMask, relationGroup, subtype, kind, link));
                    break;
                case "low" when TryHexBytes(fields[13], 0x30, out var lowRow):
                    low.Add(lowRow);
                    break;
                case "high" when TryHexBytes(fields[13], 0x34, out var highRow):
                    high.Add(highRow);
                    break;
            }
        }
        if (candidates.Count == 0 || low.Count == 0 || high.Count == 0)
            throw new InvalidDataException("绘卷敌人生成表为空或格式无效。");
        return new ScrollEnemySeedDecoder(candidates, low, high);
    }

    public bool Matches(uint seed, int category, IReadOnlyCollection<uint> desiredNameHashes)
    {
        if (desiredNameHashes.Count == 0) return true;
        if (!TryDecodeNameHashes(seed, category, out var actual)) return false;
        return desiredNameHashes.All(actual.Contains);
    }

    public bool TryDecodeNameHashes(uint seed, int category, out HashSet<uint> hashes)
    {
        hashes = new HashSet<uint>();
        if (!TryDecodeEnvironmentRows(seed, out var low, out var high) || low[0x29] != 1)
            return false;

        var categoryBit = category - 1;
        if (categoryBit is < 0 or > 4) return false;
        var eligible = _candidates.Where(candidate =>
            ((candidate.CategoryMask >> categoryBit) & 1) != 0
            && ((candidate.EnemyClass != uint.MaxValue && candidate.EnemyClass is not 0 and not 3)
                || candidate.Kind is 4 or 5)
            && !IsRestricted(candidate, high)).ToArray();
        var bosses = eligible.Where(candidate => candidate.Kind == 5).ToArray();
        var generic = eligible.Where(candidate => candidate.Kind is not 4 and not 5).ToArray();
        var type02 = generic.Where(candidate => candidate.Kind is 0 or 2).ToArray();
        var type13 = generic.Where(candidate => candidate.Kind is not 0 and not 2).ToArray();
        var budgets = new[] { ReadSingle(low, 4), ReadSingle(low, 8), ReadSingle(low, 0x0C), ReadSingle(low, 0x10), ReadSingle(low, 0x14) };
        var stageCount = Array.FindIndex(budgets, value => value <= 0f);
        if (stageCount < 0) stageCount = budgets.Length;
        var random = new GameRandom(seed & SeedMask);

        for (var stage = stageCount - 1; stage >= 0; stage--)
        {
            var budget = budgets[stage];
            var selected = new List<Candidate>();
            var working = generic.ToArray();
            var firstStage = stage == stageCount - 1;
            if (!firstStage)
            {
                var forced = RandomAffordable(ref random, type13, budget);
                if (forced is not null)
                {
                    selected.Add(forced);
                    budget -= forced.Cost;
                }
                var anchor = RandomAffordable(ref random, type02, budget);
                if (anchor is not null)
                {
                    AddHash(hashes, anchor);
                    budget -= anchor.Cost;
                    if (anchor.RelationGroup != 0)
                    {
                        var related = generic.Where(candidate => !ReferenceEquals(candidate, anchor)
                            && candidate.RelationGroup == anchor.RelationGroup).ToArray();
                        if (related.Length > 0)
                        {
                            var replacement = 0;
                            for (var index = 0; index < working.Length; index++)
                            {
                                if (working[index].Kind is not 0 and not 2) continue;
                                working[index] = related[replacement++ % related.Length];
                            }
                        }
                    }
                }
            }
            FillBudget(ref random, selected, firstStage ? bosses : working, budget,
                firstStage, low[0x2A + stage], generic);
            foreach (var candidate in selected) AddHash(hashes, candidate);
        }
        return true;
    }

    private bool TryDecodeEnvironmentRows(uint seed, out byte[] low, out byte[] high)
    {
        var state = ((seed & 0x01E3C78F) << 3) | ((seed >> 4) & 0x00E1C387);
        var lowRandom = new GameRandom(state);
        var roll = Math.Min((int)(lowRandom.NextFloat() * 10000f), 9999);
        var group = 2;
        if (roll >= 2000) group = Math.Min((int)(lowRandom.NextFloat() * 2f), 1) == 0 ? 1 : 0;
        var eligibleLow = _lowRows.Where(row => row[0x29] == group).ToArray();
        if (eligibleLow.Length == 0)
        {
            low = high = Array.Empty<byte>();
            return false;
        }
        low = eligibleLow[Math.Min((int)(lowRandom.NextFloat() * eligibleLow.Length), eligibleLow.Length - 1)];

        state = ((seed >> 14) & 0x3FFF) | ((seed & 0x3FFF) << 14);
        var highRandom = new GameRandom(state);
        var eligibleHigh = _highRows.Where(row => group == 2 || (ReadUInt16(row, 0x2E) & 2) == 0).ToArray();
        if (eligibleHigh.Length == 0)
        {
            high = Array.Empty<byte>();
            return false;
        }
        high = eligibleHigh[Math.Min((int)(highRandom.NextFloat() * eligibleHigh.Length), eligibleHigh.Length - 1)];
        return true;
    }

    private static bool IsRestricted(Candidate candidate, byte[] high)
    {
        for (var bit = 0; bit < 3; bit++)
        {
            if (((candidate.RestrictionBits >> bit) & 1) == 0) continue;
            if (bit == 0 ? ReadUInt16(high, 0x2C) != 0 : ((ReadUInt16(high, 0x2E) >> (bit - 1)) & 1) != 0)
                return true;
        }
        return false;
    }

    private static Candidate? RandomAffordable(ref GameRandom random, IReadOnlyList<Candidate> candidates, float budget)
    {
        var draw = Math.Min((int)(random.NextFloat() * 65536f), 65535);
        var eligible = candidates.Where(candidate => candidate.Cost <= budget).ToArray();
        return eligible.Length == 0 ? null : eligible[draw % eligible.Length];
    }

    private static void FillBudget(
        ref GameRandom random,
        List<Candidate> selected,
        IReadOnlyList<Candidate> candidates,
        float budget,
        bool preferLargest,
        int relatedCount,
        IReadOnlyList<Candidate> generic)
    {
        var localState = (uint)Math.Min((int)(random.NextFloat() * 65536f), 65535);
        while (budget > 0f)
        {
            var eligible = candidates.Where(candidate => candidate.Cost <= budget).ToArray();
            if (eligible.Length == 0) break;
            localState = unchecked(localState * Multiplier + 1);
            if (preferLargest)
            {
                var largest = eligible.Max(candidate => candidate.Cost);
                eligible = eligible.Where(candidate => candidate.Cost == largest).ToArray();
            }
            var chosen = eligible[(localState >> 16) % (uint)eligible.Length];
            selected.Add(chosen);
            budget -= chosen.Cost;
        }
        if (relatedCount <= 0) return;
        var ordinary = selected.Where(candidate => candidate.Kind is not 4 and not 5).ToArray();
        if (ordinary.Length == 0) return;
        localState = unchecked(localState * Multiplier + 1);
        var anchor = ordinary[(localState >> 16) % (uint)ordinary.Length];
        if (anchor.RelationGroup == 0) return;
        var related = generic.Where(candidate => candidate.RelationGroup == anchor.RelationGroup
            && !selected.Contains(candidate)).ToList();
        if (related.Count == 0) return;
        localState = unchecked(localState * Multiplier + 1);
        Shuffle(related, localState >> 16);
        for (var index = 0; index < relatedCount; index++) selected.Add(related[index % related.Count]);
    }

    private static void Shuffle(List<Candidate> items, uint seed)
    {
        var random = new Mt19937(seed);
        for (var index = 1; index < items.Count; index++)
        {
            var selected = random.Uniform(index + 1);
            if (selected != index) (items[index], items[selected]) = (items[selected], items[index]);
        }
    }

    private static void AddHash(HashSet<uint> hashes, Candidate candidate)
    {
        if (candidate.NameHash != 0) hashes.Add(candidate.NameHash);
    }

    private struct GameRandom(uint state)
    {
        private uint _state = state;
        public float NextFloat()
        {
            _state = unchecked(_state * Multiplier + 1);
            return (_state >> 16) * (1f / 65536f);
        }
    }

    private sealed class Mt19937
    {
        private readonly uint[] _values = new uint[624];
        private int _index = 624;

        public Mt19937(uint seed)
        {
            _values[0] = seed;
            for (uint index = 1; index < _values.Length; index++)
            {
                var previous = _values[index - 1];
                _values[index] = unchecked(0x6C078965 * (previous ^ (previous >> 30)) + index);
            }
        }

        public int Uniform(int count)
        {
            var unsignedCount = (uint)count;
            var limit = uint.MaxValue - ((uint.MaxValue - unsignedCount + 1) % unsignedCount);
            uint value;
            do value = NextUInt32(); while (value > limit);
            return (int)(value % unsignedCount);
        }

        private uint NextUInt32()
        {
            if (_index >= _values.Length)
            {
                for (var index = 0; index < _values.Length; index++)
                {
                    var value = (_values[index] & 0x80000000) | (_values[(index + 1) % 624] & 0x7FFFFFFF);
                    _values[index] = _values[(index + 397) % 624] ^ (value >> 1)
                        ^ ((value & 1) != 0 ? 0x9908B0DF : 0);
                }
                _index = 0;
            }
            var result = _values[_index++];
            result ^= result >> 11;
            result ^= (result << 7) & 0xFF3A58AD;
            result ^= (result << 15) & 0xFFFFDF8C;
            result ^= result >> 18;
            return result;
        }
    }

    private static float ReadSingle(byte[] data, int offset)
        => BitConverter.Int32BitsToSingle(BitConverter.ToInt32(data, offset));

    private static ushort ReadUInt16(byte[] data, int offset)
        => BitConverter.ToUInt16(data, offset);

    private static bool TryHexBytes(string text, int expectedLength, out byte[] bytes)
    {
        bytes = Array.Empty<byte>();
        try
        {
            bytes = Convert.FromHexString(text.Trim());
            return bytes.Length == expectedLength;
        }
        catch (FormatException)
        {
            return false;
        }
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
            return uint.TryParse(trimmed[2..], NumberStyles.HexNumber, CultureInfo.InvariantCulture, out value);
        return uint.TryParse(trimmed, NumberStyles.Integer, CultureInfo.InvariantCulture, out value);
    }
}
