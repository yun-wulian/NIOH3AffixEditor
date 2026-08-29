namespace Nioh3AffixEditor.Models;

public sealed record ScrollEnvironmentPreset(
    string Name,
    ushort PresetId,
    ushort PresetCopyId,
    uint ParameterCode,
    uint Flags,
    uint MissionVariant,
    uint SourceSeed,
    ushort EnvironmentKey,
    string TerrainKind,
    string Enemies,
    IReadOnlyList<ushort> ExcludedSelectionKeys,
    IReadOnlyList<uint> EnemyNameHashes)
{
    public string DisplayName => $"{Name} (0x{PresetId:X4})";
}
