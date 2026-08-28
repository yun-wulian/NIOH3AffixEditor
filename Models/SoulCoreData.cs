namespace Nioh3AffixEditor.Models;

public sealed record SoulCoreData(
    byte EquipPlusValue,
    int Quality
);

public sealed record ScrollData(byte Quality, byte ChallengeCount);
