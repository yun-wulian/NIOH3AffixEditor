namespace Nioh3AffixEditor.Models;

public sealed record SoulCoreData(
    byte EquipPlusValue,
    int Quality
);

public sealed record ScrollData(
    byte Quality,
    byte ChallengeCount,
    ushort RulePresetId = 0,
    ushort RulePresetCopyId = 0,
    uint RuleParameterCode = 0,
    uint RuleFlags = 0,
    uint MissionVariant = 0,
    uint TerrainCode = 0);
