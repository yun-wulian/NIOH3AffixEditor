using System.Collections.Concurrent;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using Nioh3AffixEditor.Models;

namespace Nioh3AffixEditor.Services;

public sealed class ScrollRuleSeedResolver
{
    private const string BuiltInResourceName = "Nioh3AffixEditor.Resources.scroll_rule_candidates.csv";
    private const uint SeedMask = 0x0FFFFFFF;
    private const uint Multiplier = 0x10DCD;
    private readonly Candidate[] _candidates;
    private readonly Dictionary<ushort, Candidate> _byKey;
    private readonly ushort[] _firstDrawKeys;
    private readonly ScrollEnemySeedDecoder _enemyDecoder;
    private readonly ConcurrentDictionary<string, uint> _cache = new(StringComparer.Ordinal);
    private readonly ConcurrentDictionary<string, byte> _missCache = new(StringComparer.Ordinal);

    private sealed record Candidate(
        ushort RuleId,
        ushort SelectionKey,
        float RankDelta,
        ushort[] Weights,
        ushort ConflictKey1,
        ushort ConflictKey2,
        bool Enabled);

    private ScrollRuleSeedResolver(IReadOnlyList<Candidate> candidates)
    {
        _candidates = candidates.ToArray();
        _byKey = _candidates.GroupBy(item => item.SelectionKey).ToDictionary(group => group.Key, group => group.First());
        var first = new List<ushort>();
        foreach (var candidate in _candidates)
        {
            if (!candidate.Enabled || candidate.SelectionKey == ushort.MaxValue) continue;
            for (var index = 0; index < candidate.Weights[2]; index++) first.Add(candidate.SelectionKey);
        }
        _firstDrawKeys = first.ToArray();
        _enemyDecoder = ScrollEnemySeedDecoder.LoadDefault();
    }

    public int CandidateCount => _candidates.Length;

    public IReadOnlySet<ushort> GetCompatibleNextKeys(IReadOnlyList<ushort> selectedKeys)
    {
        if (selectedKeys.Count >= 3 || selectedKeys.Distinct().Count() != selectedKeys.Count)
            return new HashSet<ushort>();

        var result = new HashSet<ushort>();
        foreach (var candidate in _candidates)
        {
            var key = candidate.SelectionKey;
            if (!candidate.Enabled || key is 0 or ushort.MaxValue || result.Contains(key)
                || selectedKeys.Contains(key)) continue;
            var prefix = selectedKeys.Append(key).ToArray();
            if (CanGeneratePrefix(prefix)) result.Add(key);
        }
        return result;
    }

    public bool CanTerminateAfter(IReadOnlyList<ushort> selectedKeys)
    {
        if (selectedKeys.Count is < 1 or > 3) return false;
        for (var initialRank = 1; initialRank <= 5; initialRank++)
        {
            if (TryApplyPrefix(selectedKeys, initialRank, out var currentRank)
                && currentRank == 0f) return true;
        }
        return false;
    }

    public static ScrollRuleSeedResolver LoadDefault()
    {
        var overridePath = AppPaths.GetScrollRuleCandidateTablePath();
        if (File.Exists(overridePath))
        {
            try
            {
                using var reader = new StreamReader(overridePath, Encoding.UTF8, true);
                return LoadFromCsv(reader);
            }
            catch
            {
                // Fall through to the embedded table.
            }
        }

        using var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(BuiltInResourceName)
            ?? throw new InvalidOperationException("缺少内置绘卷规则候选表。");
        using var embedded = new StreamReader(stream, Encoding.UTF8, true);
        return LoadFromCsv(embedded);
    }

    public static ScrollRuleSeedResolver LoadFromCsv(TextReader reader)
    {
        var candidates = new List<Candidate>();
        string? line;
        var first = true;
        while ((line = reader.ReadLine()) is not null)
        {
            if (string.IsNullOrWhiteSpace(line) || line.TrimStart().StartsWith('#')) continue;
            var fields = CsvFields.Parse(line);
            if (first && fields.Count > 0 && fields[0].Equals("rule_id", StringComparison.OrdinalIgnoreCase))
            {
                first = false;
                continue;
            }
            first = false;
            if (fields.Count < 11
                || !TryUInt16(fields[0], out var ruleId)
                || !TryUInt16(fields[1], out var selectionKey)
                || !float.TryParse(fields[2], NumberStyles.Float, CultureInfo.InvariantCulture, out var rankDelta)
                || !TryUInt16(fields[8], out var conflict1)
                || !TryUInt16(fields[9], out var conflict2)
                || !bool.TryParse(fields[10], out var enabled))
            {
                continue;
            }
            var weights = new ushort[5];
            var valid = true;
            for (var index = 0; index < weights.Length; index++)
                valid &= ushort.TryParse(fields[3 + index], NumberStyles.Integer, CultureInfo.InvariantCulture, out weights[index]);
            if (!valid) continue;
            candidates.Add(new Candidate(ruleId, selectionKey, rankDelta, weights, conflict1, conflict2, enabled));
        }
        if (candidates.Count == 0) throw new InvalidDataException("绘卷规则候选表为空或格式无效。");
        return new ScrollRuleSeedResolver(candidates);
    }

    public bool TryResolve(IReadOnlyList<ushort> desiredKeys, out uint seed, out string? error)
        => TryResolve(desiredKeys, Array.Empty<ushort>(), null, out seed, out error);

    public bool TryResolve(
        IReadOnlyList<ushort> desiredKeys,
        IReadOnlyCollection<ushort> excludedKeys,
        out uint seed,
        out string? error)
        => TryResolve(desiredKeys, excludedKeys, null, out seed, out error);

    public bool TryResolve(
        IReadOnlyList<ushort> desiredKeys,
        IReadOnlyCollection<ushort> excludedKeys,
        ushort? environmentKey,
        out uint seed,
        out string? error)
        => TryResolveCore(desiredKeys, excludedKeys, environmentKey,
            Array.Empty<uint>(), out seed, out error);

    public bool TryResolve(
        IReadOnlyList<ushort> desiredKeys,
        ScrollEnvironmentPreset environment,
        out uint seed,
        out string? error)
        => TryResolveCore(desiredKeys, environment.ExcludedSelectionKeys,
            environment.EnvironmentKey, environment.EnemyNameHashes, out seed, out error);

    public bool TryResolveJoint(
        IReadOnlyList<ushort> desiredKeys,
        IReadOnlyCollection<ushort> excludedKeys,
        ushort? environmentKey,
        IReadOnlyCollection<uint> enemyNameHashes,
        out uint seed,
        out string? error)
        => TryResolveCore(desiredKeys, excludedKeys, environmentKey,
            enemyNameHashes, out seed, out error);

    private bool TryResolveCore(
        IReadOnlyList<ushort> desiredKeys,
        IReadOnlyCollection<ushort> excludedKeys,
        ushort? environmentKey,
        IReadOnlyCollection<uint> enemyNameHashes,
        out uint seed,
        out string? error)
    {
        seed = 0;
        error = null;
        if (desiredKeys.Count is < 1 or > 3 || desiredKeys.Any(key => key == 0 || !_byKey.ContainsKey(key)))
        {
            error = "自定义规则必须连续选择 1 到 3 条有效规则。";
            return false;
        }
        if (desiredKeys.Distinct().Count() != desiredKeys.Count)
        {
            error = "同一条特殊规则不能重复选择。";
            return false;
        }
        var excluded = excludedKeys
            .Where(key => key != 0 && key != ushort.MaxValue)
            .ToHashSet();
        if (desiredKeys.Any(excluded.Contains))
        {
            error = "所选敌人组合会排除其中一条自定义规则，请更换敌人组合或规则。";
            return false;
        }
        var deltas = desiredKeys.Select(key => _byKey[key].RankDelta).ToArray();
        if (deltas.Length >= 2
            && ((deltas[0] > 0f && deltas[1] >= 0f) || (deltas[0] < 0f && deltas[1] <= 0f)))
        {
            error = "游戏要求规则 2 与规则 1 的等级增减方向相反，请调整规则顺序或档位。";
            return false;
        }
        if (deltas.Length < 3)
        {
            var requiredInitialRank = deltas.Sum();
            if (requiredInitialRank < 1f || requiredInitialRank > 5f || requiredInitialRank != MathF.Truncate(requiredInitialRank))
            {
                error = "该组合无法让规则等级预算在最后一个槽位归零，请调整规则顺序或档位。";
                return false;
            }
        }

        var cacheKey = string.Join('-', desiredKeys.Select(key => key.ToString("X4", CultureInfo.InvariantCulture)))
            + "/" + string.Join('-', excluded.Order().Select(
                key => key.ToString("X4", CultureInfo.InvariantCulture)))
            + "/" + (environmentKey?.ToString("X4", CultureInfo.InvariantCulture) ?? "----");
        if (enemyNameHashes.Count > 0)
            cacheKey += "/" + string.Join('-', enemyNameHashes.Order()
                .Select(hash => hash.ToString("X8", CultureInfo.InvariantCulture)));
        if (_cache.TryGetValue(cacheKey, out seed)) return true;
        if (_missCache.ContainsKey(cacheKey))
        {
            error = enemyNameHashes.Count > 0
                ? "该规则顺序与精确敌人组合无法由同一个绘卷种子产生，请调整规则顺序、档位或敌人组合。"
                : "该规则顺序与当前环境约束无法由同一个绘卷种子产生，请调整选项。";
            return false;
        }

        var firstDrawKeys = excluded.Count == 0 ? _firstDrawKeys : BuildFirstDrawKeys(excluded);
        if (firstDrawKeys.Length == 0)
        {
            error = "所选敌人组合没有可用的首条特殊规则。";
            return false;
        }

        long found = -1;
        var workers = Math.Max(1, Environment.ProcessorCount);
        Parallel.For(0, workers, (worker, loopState) =>
        {
            for (ulong raw = (uint)worker; raw <= SeedMask; raw += (uint)workers)
            {
                if (Volatile.Read(ref found) >= 0)
                {
                    loopState.Stop();
                    break;
                }
                var candidateSeed = (uint)raw;
                if (environmentKey.HasValue
                    && !ScrollEnvironmentSeedDecoder.Matches(candidateSeed, environmentKey.Value)) continue;
                if (!MatchesCore(candidateSeed, desiredKeys, excluded, firstDrawKeys)) continue;
                if (enemyNameHashes.Count > 0
                    && !_enemyDecoder.Matches(candidateSeed, 3, enemyNameHashes)) continue;
                Interlocked.CompareExchange(ref found, candidateSeed, -1);
                loopState.Stop();
                break;
            }
        });

        if (found < 0)
        {
            _missCache[cacheKey] = 0;
            error = environmentKey.HasValue
                ? enemyNameHashes.Count > 0
                    ? "该规则顺序与精确敌人组合无法由同一个绘卷种子产生，请调整规则顺序、档位或敌人组合。"
                    : "该规则顺序与敌人环境分类无法由同一个绘卷种子产生，请调整规则顺序、档位或敌人组合。"
                : "该规则顺序无法由游戏的绘卷生成算法产生，请调整规则顺序或档位。";
            return false;
        }
        seed = (uint)found;
        _cache[cacheKey] = seed;
        return true;
    }

    public bool Matches(uint seed, IReadOnlyList<ushort> desiredKeys)
        => Matches(seed, desiredKeys, Array.Empty<ushort>());

    public bool Matches(
        uint seed,
        IReadOnlyList<ushort> desiredKeys,
        IReadOnlyCollection<ushort> excludedKeys)
    {
        var excluded = excludedKeys
            .Where(key => key != 0 && key != ushort.MaxValue)
            .ToHashSet();
        var firstDrawKeys = excluded.Count == 0 ? _firstDrawKeys : BuildFirstDrawKeys(excluded);
        return MatchesCore(seed, desiredKeys, excluded, firstDrawKeys);
    }

    private bool MatchesCore(
        uint seed,
        IReadOnlyList<ushort> desiredKeys,
        IReadOnlySet<ushort> excludedKeys,
        ushort[] firstDrawKeys)
    {
        if (desiredKeys.Count is < 1 or > 3 || firstDrawKeys.Length == 0
            || desiredKeys.Any(excludedKeys.Contains)) return false;
        var state = seed & SeedMask;
        var initialRank = Math.Min((int)(NextFloat(ref state) * 5f), 4) + 1;
        var firstDraw = Math.Min((int)(NextFloat(ref state) * firstDrawKeys.Length), firstDrawKeys.Length - 1);
        var firstKey = firstDrawKeys[firstDraw];
        if (firstKey != desiredKeys[0] || !_byKey.TryGetValue(firstKey, out var firstCandidate)) return false;

        Span<ushort> selected = stackalloc ushort[3];
        selected[0] = firstKey;
        var selectedCount = 1;
        var currentRank = (float)initialRank - firstCandidate.RankDelta;
        if (currentRank == 0f) return desiredKeys.Count == 1;
        Span<int> eligible = stackalloc int[_candidates.Length];
        Span<ushort> weights = stackalloc ushort[_candidates.Length];

        for (var slot = 1; slot < 3; slot++)
        {
            var eligibleCount = 0;
            var totalWeight = 0;
            var largestAbsoluteDelta = 0f;

            for (var index = 0; index < _candidates.Length; index++)
            {
                var candidate = _candidates[index];
                var key = candidate.SelectionKey;
                if (!candidate.Enabled || excludedKeys.Contains(key)
                    || Contains(selected, selectedCount, key)) continue;
                if (key != 0 && HasConflict(selected, selectedCount, candidate)) continue;

                var delta = candidate.RankDelta;
                if (slot == 1)
                {
                    var rankChange = currentRank - initialRank;
                    if (rankChange < 0f && delta >= 0f) continue;
                    if (rankChange > 0f && delta <= 0f) continue;
                }
                else
                {
                    if (currentRank < 0f && delta > 0f) continue;
                    if (currentRank > 0f && delta < 0f) continue;
                    var absoluteDelta = MathF.Abs(delta);
                    if (absoluteDelta > MathF.Abs(currentRank) || largestAbsoluteDelta > absoluteDelta) continue;
                    if (absoluteDelta > largestAbsoluteDelta) largestAbsoluteDelta = absoluteDelta;
                }

                var weight = candidate.Weights[2];
                eligible[eligibleCount] = index;
                weights[eligibleCount] = weight;
                eligibleCount++;
                totalWeight += weight;
            }

            if (totalWeight == 0) return desiredKeys.Count == selectedCount;
            var remaining = Math.Min((int)(NextFloat(ref state) * totalWeight), totalWeight - 1);
            Candidate? chosen = null;
            for (var index = 0; index < eligibleCount; index++)
            {
                if (remaining < weights[index])
                {
                    chosen = _candidates[eligible[index]];
                    break;
                }
                remaining -= weights[index];
            }
            if (chosen is null || selectedCount >= desiredKeys.Count || chosen.SelectionKey != desiredKeys[selectedCount])
                return false;

            selected[selectedCount++] = chosen.SelectionKey;
            currentRank -= chosen.RankDelta;
            if (currentRank == 0f) return desiredKeys.Count == selectedCount;
        }
        return desiredKeys.Count == selectedCount;
    }

    private bool CanGeneratePrefix(IReadOnlyList<ushort> keys)
    {
        if (keys.Count is < 1 or > 3 || keys.Distinct().Count() != keys.Count
            || !_firstDrawKeys.Contains(keys[0])) return false;
        for (var initialRank = 1; initialRank <= 5; initialRank++)
            if (TryApplyPrefix(keys, initialRank, out _)) return true;
        return false;
    }

    private bool TryApplyPrefix(IReadOnlyList<ushort> keys, int initialRank, out float currentRank)
    {
        currentRank = 0f;
        if (!_byKey.TryGetValue(keys[0], out var first)) return false;
        Span<ushort> selected = stackalloc ushort[3];
        selected[0] = keys[0];
        var selectedCount = 1;
        currentRank = initialRank - first.RankDelta;
        if (keys.Count == 1) return true;
        if (currentRank == 0f) return false;

        for (var slot = 1; slot < keys.Count; slot++)
        {
            var desiredKey = keys[slot];
            var desiredIsEligible = false;
            var largestAbsoluteDelta = 0f;
            for (var index = 0; index < _candidates.Length; index++)
            {
                var candidate = _candidates[index];
                var key = candidate.SelectionKey;
                if (!candidate.Enabled || Contains(selected, selectedCount, key)) continue;
                if (key != 0 && HasConflict(selected, selectedCount, candidate)) continue;

                var delta = candidate.RankDelta;
                if (slot == 1)
                {
                    var rankChange = currentRank - initialRank;
                    if (rankChange < 0f && delta >= 0f) continue;
                    if (rankChange > 0f && delta <= 0f) continue;
                }
                else
                {
                    if (currentRank < 0f && delta > 0f) continue;
                    if (currentRank > 0f && delta < 0f) continue;
                    var absoluteDelta = MathF.Abs(delta);
                    if (absoluteDelta > MathF.Abs(currentRank) || largestAbsoluteDelta > absoluteDelta) continue;
                    if (absoluteDelta > largestAbsoluteDelta) largestAbsoluteDelta = absoluteDelta;
                }
                if (key == desiredKey && candidate.Weights[2] > 0) desiredIsEligible = true;
            }
            if (!desiredIsEligible || !_byKey.TryGetValue(desiredKey, out var desired)) return false;
            selected[selectedCount++] = desiredKey;
            currentRank -= desired.RankDelta;
            if (slot + 1 < keys.Count && currentRank == 0f) return false;
        }
        return true;
    }

    private ushort[] BuildFirstDrawKeys(IReadOnlySet<ushort> excludedKeys)
    {
        var first = new List<ushort>();
        foreach (var candidate in _candidates)
        {
            if (!candidate.Enabled || candidate.SelectionKey == ushort.MaxValue
                || excludedKeys.Contains(candidate.SelectionKey)) continue;
            for (var index = 0; index < candidate.Weights[2]; index++)
                first.Add(candidate.SelectionKey);
        }
        return first.ToArray();
    }

    private bool HasConflict(ReadOnlySpan<ushort> selected, int count, Candidate candidate)
    {
        for (var index = 0; index < count; index++)
        {
            if (!_byKey.TryGetValue(selected[index], out var previous)) continue;
            if (SameNonZero(candidate.ConflictKey1, previous.ConflictKey1)
                || SameNonZero(candidate.ConflictKey1, previous.ConflictKey2)
                || SameNonZero(candidate.ConflictKey2, previous.ConflictKey1)
                || SameNonZero(candidate.ConflictKey2, previous.ConflictKey2)) return true;
        }
        return false;
    }

    private static bool SameNonZero(ushort left, ushort right) => left != 0 && left == right;

    private static bool Contains(ReadOnlySpan<ushort> values, int count, ushort key)
    {
        for (var index = 0; index < count; index++) if (values[index] == key) return true;
        return false;
    }

    private static float NextFloat(ref uint state)
    {
        state = unchecked(state * Multiplier + 1u);
        return (state >> 16) * (1f / 65536f);
    }

    private static bool TryUInt16(string text, out ushort value)
    {
        var trimmed = text.Trim();
        if (trimmed.StartsWith("0x", StringComparison.OrdinalIgnoreCase))
            return ushort.TryParse(trimmed[2..], NumberStyles.HexNumber, CultureInfo.InvariantCulture, out value);
        return ushort.TryParse(trimmed, NumberStyles.Integer, CultureInfo.InvariantCulture, out value);
    }
}
