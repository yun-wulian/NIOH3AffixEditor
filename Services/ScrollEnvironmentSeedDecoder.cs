namespace Nioh3AffixEditor.Services;

/// <summary>
/// Pure implementation of the two environment selectors used by the scroll
/// decoder. The ordered records were exported from the game's A98/A88 runtime
/// tables; no game process access is required at run time.
/// </summary>
public static class ScrollEnvironmentSeedDecoder
{
    private const uint Multiplier = 0x10DCD;
    private const int AlternateGroupThreshold = 2000;

    private readonly record struct LowRecord(byte Value, byte Group);
    private readonly record struct HighRecord(byte Value, bool RestrictedPool);

    private static readonly LowRecord[] LowRecords =
    [
        new(0x57, 0), new(0x6F, 0),
        new(0x4C, 1), new(0x7D, 1),
        new(0x48, 2), new(0x8E, 2), new(0x62, 2),
    ];

    private static readonly HighRecord[] HighRecords =
    [
        new(0xD4, true),  new(0x8E, true),  new(0xA3, true),  new(0xD1, false),
        new(0x0B, true),  new(0x79, true),  new(0x2D, false), new(0x37, true),
        new(0x57, true),  new(0x2C, true),  new(0xD8, false), new(0x74, true),
        new(0xEE, true),  new(0x63, false), new(0x08, false), new(0xB9, false),
        new(0x40, true),  new(0x45, true),  new(0x64, true),  new(0xFB, true),
    ];

    public static ushort Decode(uint seed)
    {
        var low = DecodeLow(seed, out var group);
        var high = DecodeHigh(seed, group);
        return (ushort)(low | (high << 8));
    }

    public static bool Matches(uint seed, ushort environmentKey)
        => Decode(seed) == environmentKey;

    private static byte DecodeLow(uint seed, out byte group)
    {
        var state = ((seed & 0x01E3C78Fu) << 3)
            | ((seed >> 4) & 0x00E1C387u);
        var roll = Math.Min((int)(NextFloat(ref state) * 10_000f), 9_999);
        group = 2;
        if (roll >= AlternateGroupThreshold)
        {
            var alternate = Math.Min((int)(NextFloat(ref state) * 2f), 1);
            group = alternate == 0 ? (byte)1 : (byte)0;
        }

        Span<byte> values = stackalloc byte[3];
        var count = 0;
        foreach (var record in LowRecords)
            if (record.Group == group) values[count++] = record.Value;
        return values[Choose(ref state, count)];
    }

    private static byte DecodeHigh(uint seed, byte lowGroup)
    {
        var state = ((seed >> 14) & 0x3FFFu) | ((seed & 0x3FFFu) << 14);
        Span<byte> values = stackalloc byte[HighRecords.Length];
        var count = 0;
        foreach (var record in HighRecords)
            if (lowGroup == 2 || record.RestrictedPool) values[count++] = record.Value;
        return values[Choose(ref state, count)];
    }

    private static int Choose(ref uint state, int count)
        => Math.Min((int)(NextFloat(ref state) * count), count - 1);

    private static float NextFloat(ref uint state)
    {
        state = unchecked(state * Multiplier + 1u);
        return (state >> 16) * (1f / 65536f);
    }
}
