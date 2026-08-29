namespace Nioh3AffixEditor.Services;

public static class AppPaths
{
    public static string GetAppDataDir()
        => System.IO.Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Nioh3AffixEditor");

    public static string GetUpdateCachePath()
        => System.IO.Path.Combine(GetAppDataDir(), "update_cache.json");

    public static string GetPresetPath()
        => System.IO.Path.Combine(GetAppDataDir(), "affix_preset.json");

    public static string GetAffixIdTablePath()
        => System.IO.Path.Combine(GetAppDataDir(), "affix_id_table.csv");

    public static string GetItemIdTablePath()
        => System.IO.Path.Combine(GetAppDataDir(), "item_id_table.csv");

    public static string GetUnderworldSkillTablePath()
        => System.IO.Path.Combine(GetAppDataDir(), "underworld_skill_table.csv");

    public static string GetScrollRulePresetTablePath()
        => System.IO.Path.Combine(GetAppDataDir(), "scroll_rule_presets.csv");

    public static string GetScrollRuleVariantTablePath()
        => System.IO.Path.Combine(GetAppDataDir(), "scroll_rule_variants.csv");

    public static string GetScrollRuleCandidateTablePath()
        => System.IO.Path.Combine(GetAppDataDir(), "scroll_rule_candidates.csv");

    public static string GetScrollEnvironmentPresetTablePath()
        => System.IO.Path.Combine(GetAppDataDir(), "scroll_environment_presets.csv");

    public static string GetScrollEnemyCombinationTablePath()
        => System.IO.Path.Combine(GetAppDataDir(), "scroll_enemy_combinations.csv");
}
