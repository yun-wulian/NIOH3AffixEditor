namespace Nioh3AffixEditor.Models;

public sealed record ScrollRulePreset(
    string Name,
    ushort PresetId,
    ushort PresetCopyId,
    uint ParameterCode,
    uint Flags,
    uint MissionVariant,
    uint TerrainCode,
    string Rule1,
    string Rule2,
    string Rule3)
{
    public string DisplayName => $"{Name} (0x{PresetId:X4})";
}
