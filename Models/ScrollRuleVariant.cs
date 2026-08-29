namespace Nioh3AffixEditor.Models;

public sealed record ScrollRuleVariant(
    string Family,
    string Target,
    string Tier,
    string Display,
    ushort RuleId,
    ushort SelectionKey,
    float RankDelta,
    bool Selectable);
