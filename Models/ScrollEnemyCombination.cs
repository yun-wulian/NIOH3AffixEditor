namespace Nioh3AffixEditor.Models;

public sealed record ScrollEnemyCombination(
    uint Seed,
    string Enemy1,
    string Enemy2,
    string Enemy3,
    uint Hash1,
    uint Hash2,
    uint Hash3)
{
    public IReadOnlyList<uint> NameHashes => new[] { Hash1, Hash2, Hash3 }
        .Where(value => value != 0)
        .ToArray();

    public string EnemyNames => string.Join("／",
        new[] { Enemy1, Enemy2, Enemy3 }.Where(value => !string.IsNullOrWhiteSpace(value)));

    public string DisplayName => $"{EnemyNames}  (0x{Seed:X8})";
}
