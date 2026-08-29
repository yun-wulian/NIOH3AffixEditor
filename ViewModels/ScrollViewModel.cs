using Nioh3AffixEditor.Infrastructure;
using Nioh3AffixEditor.Models;
using Nioh3AffixEditor.Services;

namespace Nioh3AffixEditor.ViewModels;

public sealed class ScrollViewModel : ObservableObject
{
    private const string NoRuleOption = "（无）";
    private const string DefaultEnvironmentOption = "默认规则基底（环境随种子生成）";
    private const ushort CustomPresetId = 0x01C6;
    private const uint CustomParameterCode = 0x132E29AA;
    private const uint CustomFlags = 0x0F800080;
    private const uint CustomMissionVariant = 0x000044DE;
    private readonly ScrollRulePresetTable _presetTable;
    private readonly ScrollRuleVariantTable _variantTable;
    private readonly ScrollRuleSeedResolver? _seedResolver;
    private readonly ScrollEnvironmentPresetTable _environmentTable;
    private readonly ScrollEnemyCombinationTable _enemyCombinationTable;
    private readonly List<string> _allPresetOptions;
    private string _qualityText = "";
    private string _challengeCountText = "";
    private string _rulePresetText = "";
    private IReadOnlyList<string> _filteredRulePresetOptions = Array.Empty<string>();
    private string? _selectedRulePresetOption;
    private bool _isRulePresetDropDownOpen;
    private string _rule1Text = "-";
    private string _rule2Text = "-";
    private string _rule3Text = "-";
    private string _parameterCodeText = "-";
    private string _flagsText = "-";
    private string _missionVariantText = "-";
    private string _terrainCodeText = "-";
    private ScrollRulePreset? _selectedPreset;
    private bool _useCustomRules;
    private IReadOnlyList<string> _customRule1Options = Array.Empty<string>();
    private IReadOnlyList<string> _customRule2Options = Array.Empty<string>();
    private IReadOnlyList<string> _customRule3Options = Array.Empty<string>();
    private string? _selectedCustomRule1;
    private string? _selectedCustomRule2 = NoRuleOption;
    private string? _selectedCustomRule3 = NoRuleOption;
    private string? _selectedCustomEnvironment = DefaultEnvironmentOption;
    private string _enemyCombinationText = "";
    private IReadOnlyList<string> _filteredEnemyCombinationOptions = Array.Empty<string>();
    private string? _selectedEnemyCombinationOption;
    private bool _isEnemyCombinationDropDownOpen;
    private ScrollEnemyCombination? _selectedEnemyCombination;
    private string _customRuleStatusText = "选择具体规则后，应用时会离线搜索对应的地形种子。";
    private ScrollData? _lastCustomData;
    private string[] _lastCustomDisplays = Array.Empty<string>();
    private ScrollData? _currentData;
    private bool _isUpdating;

    public ScrollViewModel(
        ScrollRulePresetTable presetTable,
        ScrollRuleVariantTable? variantTable = null,
        ScrollRuleSeedResolver? seedResolver = null,
        ScrollEnvironmentPresetTable? environmentTable = null,
        ScrollEnemyCombinationTable? enemyCombinationTable = null)
    {
        _presetTable = presetTable ?? throw new ArgumentNullException(nameof(presetTable));
        _variantTable = variantTable ?? ScrollRuleVariantTable.Empty();
        _seedResolver = seedResolver;
        _environmentTable = environmentTable ?? ScrollEnvironmentPresetTable.Empty();
        _enemyCombinationTable = enemyCombinationTable ?? ScrollEnemyCombinationTable.Empty();
        _allPresetOptions = presetTable.Options.ToList();
        _filteredRulePresetOptions = _allPresetOptions;
        CustomEnvironmentOptions = new[] { DefaultEnvironmentOption }
            .Concat(_environmentTable.Options).ToList();
        RefreshCustomRuleOptions();
    }

    public string QualityText { get => _qualityText; set => SetProperty(ref _qualityText, value); }
    public string ChallengeCountText { get => _challengeCountText; set => SetProperty(ref _challengeCountText, value); }

    public string RulePresetText
    {
        get => _rulePresetText;
        set
        {
            if (!SetProperty(ref _rulePresetText, value) || _isUpdating) return;
            if (_selectedRulePresetOption is not null
                && !string.Equals(_selectedRulePresetOption, value, StringComparison.OrdinalIgnoreCase))
            {
                _selectedRulePresetOption = null;
                _selectedPreset = null;
                OnPropertyChanged(nameof(SelectedRulePresetOption));
            }
            UpdateFilteredOptions(value);
        }
    }

    public IReadOnlyList<string> FilteredRulePresetOptions
    {
        get => _filteredRulePresetOptions;
        private set => SetProperty(ref _filteredRulePresetOptions, value);
    }

    public string? SelectedRulePresetOption
    {
        get => _selectedRulePresetOption;
        set
        {
            if (!SetProperty(ref _selectedRulePresetOption, value) || string.IsNullOrWhiteSpace(value)) return;
            if (!_presetTable.TryResolve(value, out var preset)) return;
            _selectedPreset = preset;
            UseCustomRules = false;
            _isUpdating = true;
            try
            {
                RulePresetText = preset.DisplayName;
                SetRuleDisplay(preset);
                FilteredRulePresetOptions = _allPresetOptions;
                IsRulePresetDropDownOpen = false;
            }
            finally
            {
                _isUpdating = false;
            }
        }
    }

    public bool IsRulePresetDropDownOpen
    {
        get => _isRulePresetDropDownOpen;
        set => SetProperty(ref _isRulePresetDropDownOpen, value);
    }

    public string Rule1Text { get => _rule1Text; private set => SetProperty(ref _rule1Text, value); }
    public string Rule2Text { get => _rule2Text; private set => SetProperty(ref _rule2Text, value); }
    public string Rule3Text { get => _rule3Text; private set => SetProperty(ref _rule3Text, value); }
    public string ParameterCodeText { get => _parameterCodeText; private set => SetProperty(ref _parameterCodeText, value); }
    public string FlagsText { get => _flagsText; private set => SetProperty(ref _flagsText, value); }
    public string MissionVariantText { get => _missionVariantText; private set => SetProperty(ref _missionVariantText, value); }
    public string TerrainCodeText { get => _terrainCodeText; private set => SetProperty(ref _terrainCodeText, value); }
    public IReadOnlyList<string> CustomRule1Options
    {
        get => _customRule1Options;
        private set => SetProperty(ref _customRule1Options, value);
    }
    public IReadOnlyList<string> CustomRule2Options
    {
        get => _customRule2Options;
        private set => SetProperty(ref _customRule2Options, value);
    }
    public IReadOnlyList<string> CustomRule3Options
    {
        get => _customRule3Options;
        private set => SetProperty(ref _customRule3Options, value);
    }
    public IReadOnlyList<string> CustomEnvironmentOptions { get; }
    public string EnemyCombinationText
    {
        get => _enemyCombinationText;
        set
        {
            if (!SetProperty(ref _enemyCombinationText, value) || _isUpdating) return;
            if (_selectedEnemyCombinationOption is not null
                && !string.Equals(_selectedEnemyCombinationOption, value, StringComparison.OrdinalIgnoreCase))
            {
                _selectedEnemyCombinationOption = null;
                _selectedEnemyCombination = null;
                OnPropertyChanged(nameof(SelectedEnemyCombinationOption));
            }
            FilteredEnemyCombinationOptions = _enemyCombinationTable.Search(value);
            IsEnemyCombinationDropDownOpen = FilteredEnemyCombinationOptions.Count > 0
                && !_enemyCombinationTable.TryResolve(value, out _);
        }
    }
    public IReadOnlyList<string> FilteredEnemyCombinationOptions
    {
        get => _filteredEnemyCombinationOptions;
        private set => SetProperty(ref _filteredEnemyCombinationOptions, value);
    }
    public string? SelectedEnemyCombinationOption
    {
        get => _selectedEnemyCombinationOption;
        set
        {
            if (!SetProperty(ref _selectedEnemyCombinationOption, value)
                || !_enemyCombinationTable.TryResolve(value, out var combination)) return;
            _selectedEnemyCombination = combination;
            _isUpdating = true;
            try
            {
                EnemyCombinationText = combination.DisplayName;
                FilteredEnemyCombinationOptions = new[] { combination.DisplayName };
                IsEnemyCombinationDropDownOpen = false;
                RefreshCustomRuleOptions();
                CustomRuleStatusText = $"已选择敌人组合：{combination.EnemyNames}。规则列表已排除生成算法不允许的顺序；应用时会验证联合种子。";
            }
            finally { _isUpdating = false; }
        }
    }
    public bool IsEnemyCombinationDropDownOpen
    {
        get => _isEnemyCombinationDropDownOpen;
        set => SetProperty(ref _isEnemyCombinationDropDownOpen, value);
    }
    public bool HasEnemyCombinations => _enemyCombinationTable.Count > 0;
    public bool HasCustomRuleOptions => CustomRule1Options.Count > 0 && _seedResolver is not null;
    public bool UseCustomRules
    {
        get => _useCustomRules;
        set
        {
            if (!SetProperty(ref _useCustomRules, value)) return;
            CustomRuleStatusText = value
                ? "规则列表会按等级预算、顺序与冲突组逐级过滤；应用时再验证敌人组合的联合种子。"
                : "选择具体规则后，应用时会离线搜索对应的地形种子。";
            if (value) RefreshCustomRuleOptions();
        }
    }
    public string? SelectedCustomRule1
    {
        get => _selectedCustomRule1;
        set
        {
            if (!SetProperty(ref _selectedCustomRule1, value)) return;
            RefreshCustomRuleOptions();
        }
    }
    public string? SelectedCustomRule2
    {
        get => _selectedCustomRule2;
        set
        {
            if (!SetProperty(ref _selectedCustomRule2, value)) return;
            RefreshCustomRuleOptions();
        }
    }
    public string? SelectedCustomRule3 { get => _selectedCustomRule3; set => SetProperty(ref _selectedCustomRule3, value); }
    public string? SelectedCustomEnvironment
    {
        get => _selectedCustomEnvironment;
        set
        {
            if (!SetProperty(ref _selectedCustomEnvironment, value) || !UseCustomRules) return;
            CustomRuleStatusText = value == DefaultEnvironmentOption
                ? "使用已验证的默认任务基底；环境由最终规则种子生成。"
                : $"使用敌人组合基底：{value}。关联地形仍会随最终规则种子变化。";
        }
    }
    public string CustomRuleStatusText { get => _customRuleStatusText; private set => SetProperty(ref _customRuleStatusText, value); }

    public bool TryToData(out ScrollData data, out string? error)
    {
        data = default!;
        error = null;
        if (!byte.TryParse(QualityText, out var quality))
        {
            error = "Invalid Scroll Quality.";
            return false;
        }
        if (!byte.TryParse(ChallengeCountText, out var challengeCount))
        {
            error = "Invalid Scroll Challenge Count.";
            return false;
        }

        if (UseCustomRules)
        {
            if (_seedResolver is null)
            {
                error = "绘卷规则种子解析器不可用。";
                return false;
            }
            var selected = new[] { SelectedCustomRule1, SelectedCustomRule2, SelectedCustomRule3 };
            var keys = new List<ushort>();
            var displays = new List<string>();
            var reachedEmpty = false;
            foreach (var option in selected)
            {
                if (string.IsNullOrWhiteSpace(option) || option == NoRuleOption)
                {
                    reachedEmpty = true;
                    continue;
                }
                if (reachedEmpty)
                {
                    error = "自定义规则必须从规则 1 开始连续选择，不能留空中间槽位。";
                    return false;
                }
                if (!_variantTable.TryResolve(option, out var variant) || !variant.Selectable)
                {
                    error = $"无法解析自定义规则：{option}";
                    return false;
                }
                keys.Add(variant.SelectionKey);
                displays.Add(variant.Display);
            }
            var presetId = CustomPresetId;
            var presetCopyId = CustomPresetId;
            var parameterCode = CustomParameterCode;
            var flags = CustomFlags;
            var missionVariant = CustomMissionVariant;
            ScrollEnvironmentPreset? environment = null;
            if (_environmentTable.TryResolve(SelectedCustomEnvironment, out var selectedEnvironment))
            {
                environment = selectedEnvironment;
                presetId = environment.PresetId;
                presetCopyId = environment.PresetCopyId;
                parameterCode = environment.ParameterCode;
                flags = environment.Flags;
                missionVariant = environment.MissionVariant;
            }
            uint terrainSeed;
            bool resolved;
            if (_selectedEnemyCombination is not null)
            {
                resolved = _seedResolver.TryResolveJoint(
                    keys,
                    environment?.ExcludedSelectionKeys ?? Array.Empty<ushort>(),
                    environment?.EnvironmentKey,
                    _selectedEnemyCombination.NameHashes,
                    out terrainSeed,
                    out error);
            }
            else
            {
                resolved = environment is not null
                    ? _seedResolver.TryResolve(keys, environment, out terrainSeed, out error)
                    : _seedResolver.TryResolve(keys, out terrainSeed, out error);
            }
            if (!resolved)
                return false;

            data = new ScrollData(quality, challengeCount, presetId, presetCopyId,
                parameterCode, flags, missionVariant, terrainSeed);
            _lastCustomData = data;
            _lastCustomDisplays = displays.ToArray();
            Rule1Text = displays.ElementAtOrDefault(0) ?? "无";
            Rule2Text = displays.ElementAtOrDefault(1) ?? "无";
            Rule3Text = displays.ElementAtOrDefault(2) ?? "无";
            ParameterCodeText = $"0x{parameterCode:X8}";
            FlagsText = $"0x{flags:X8}";
            MissionVariantText = $"0x{missionVariant:X8}";
            TerrainCodeText = $"0x{terrainSeed:X8}";
            CustomRuleStatusText = _selectedEnemyCombination is not null
                ? $"已使用精确敌人组合：{_selectedEnemyCombination.EnemyNames}；种子 0x{terrainSeed:X8}。"
                : environment is not null
                ? environment.EnemyNameHashes.Count > 0
                    ? $"已解析联合种子 0x{terrainSeed:X8}；精确敌人组合：{environment.Enemies}。"
                    : $"已解析联合种子 0x{terrainSeed:X8}；环境分类：{environment.Enemies}（尚未精确验证）。"
                : $"已解析地形种子 0x{terrainSeed:X8}。";
            return true;
        }

        if (_selectedEnemyCombination is not null)
        {
            if (_selectedPreset is not null)
            {
                data = new ScrollData(quality, challengeCount,
                    _selectedPreset.PresetId, _selectedPreset.PresetCopyId,
                    _selectedPreset.ParameterCode, _selectedPreset.Flags,
                    _selectedPreset.MissionVariant, _selectedEnemyCombination.Seed);
                CustomRuleStatusText = $"将敌人组合改为：{_selectedEnemyCombination.EnemyNames}。特殊规则会由新种子重新生成。";
                return true;
            }
            if (_currentData is not null)
            {
                data = _currentData with
                {
                    Quality = quality,
                    ChallengeCount = challengeCount,
                    TerrainCode = _selectedEnemyCombination.Seed,
                };
                CustomRuleStatusText = $"将敌人组合改为：{_selectedEnemyCombination.EnemyNames}。特殊规则会由新种子重新生成。";
                return true;
            }
            error = "请先刷新当前绘卷或选择任务预设，再应用敌人组合。";
            return false;
        }

        if (_selectedPreset is not null)
        {
            data = new ScrollData(quality, challengeCount,
                _selectedPreset.PresetId, _selectedPreset.PresetCopyId,
                _selectedPreset.ParameterCode, _selectedPreset.Flags,
                _selectedPreset.MissionVariant, _selectedPreset.TerrainCode);
            return true;
        }

        if (_currentData is not null && RulePresetText.StartsWith("未收录预设", StringComparison.Ordinal))
        {
            data = _currentData with { Quality = quality, ChallengeCount = challengeCount };
            return true;
        }

        error = "请选择列表中的特殊规则预设，或点击刷新恢复当前绘卷数据。";
        return false;
    }

    public void SetFromData(ScrollData data)
    {
        _currentData = data;
        if (_lastCustomData is not null && HasSameRuleHeader(_lastCustomData, data))
        {
            _selectedPreset = null;
            _isUpdating = true;
            try
            {
                QualityText = data.Quality.ToString();
                ChallengeCountText = data.ChallengeCount.ToString();
                _selectedRulePresetOption = null;
                OnPropertyChanged(nameof(SelectedRulePresetOption));
                RulePresetText = "自定义具体规则";
                Rule1Text = _lastCustomDisplays.ElementAtOrDefault(0) ?? "无";
                Rule2Text = _lastCustomDisplays.ElementAtOrDefault(1) ?? "无";
                Rule3Text = _lastCustomDisplays.ElementAtOrDefault(2) ?? "无";
                ParameterCodeText = $"0x{data.RuleParameterCode:X8}";
                FlagsText = $"0x{data.RuleFlags:X8}";
                MissionVariantText = $"0x{data.MissionVariant:X8}";
                TerrainCodeText = $"0x{data.TerrainCode:X8}";
                UseCustomRules = true;
                CustomRuleStatusText = $"游戏内头部已刷新：地形种子 0x{data.TerrainCode:X8}。";
                FilteredRulePresetOptions = _allPresetOptions;
                IsRulePresetDropDownOpen = false;
            }
            finally
            {
                _isUpdating = false;
            }
            return;
        }
        var preset = _presetTable.FindExact(
            data.RulePresetId, data.RulePresetCopyId, data.RuleParameterCode, data.RuleFlags,
            data.MissionVariant, data.TerrainCode);
        _selectedPreset = preset;
        UseCustomRules = false;
        _isUpdating = true;
        try
        {
            QualityText = data.Quality.ToString();
            ChallengeCountText = data.ChallengeCount.ToString();
            ParameterCodeText = $"0x{data.RuleParameterCode:X8}";
            FlagsText = $"0x{data.RuleFlags:X8}";
            MissionVariantText = $"0x{data.MissionVariant:X8}";
            TerrainCodeText = $"0x{data.TerrainCode:X8}";
            if (preset is not null)
            {
                _selectedRulePresetOption = preset.DisplayName;
                OnPropertyChanged(nameof(SelectedRulePresetOption));
                RulePresetText = preset.DisplayName;
                SetRuleDisplay(preset);
            }
            else
            {
                _selectedRulePresetOption = null;
                OnPropertyChanged(nameof(SelectedRulePresetOption));
                RulePresetText = $"未收录预设 (0x{data.RulePresetId:X4})";
                Rule1Text = "未解析";
                Rule2Text = "未解析";
                Rule3Text = "未解析";
            }
            FilteredRulePresetOptions = _allPresetOptions;
            IsRulePresetDropDownOpen = false;
        }
        finally
        {
            _isUpdating = false;
        }
    }

    private void SetRuleDisplay(ScrollRulePreset preset)
    {
        Rule1Text = preset.Rule1;
        Rule2Text = preset.Rule2;
        Rule3Text = preset.Rule3;
        ParameterCodeText = $"0x{preset.ParameterCode:X8}";
        FlagsText = $"0x{preset.Flags:X8}";
        MissionVariantText = $"0x{preset.MissionVariant:X8}";
        TerrainCodeText = $"0x{preset.TerrainCode:X8}";
    }

    private static bool HasSameRuleHeader(ScrollData left, ScrollData right)
        => left.RulePresetId == right.RulePresetId
            && left.RulePresetCopyId == right.RulePresetCopyId
            && left.RuleParameterCode == right.RuleParameterCode
            && left.RuleFlags == right.RuleFlags
            && left.MissionVariant == right.MissionVariant
            && left.TerrainCode == right.TerrainCode;

    private void RefreshCustomRuleOptions()
    {
        if (_seedResolver is null)
        {
            CustomRule1Options = Array.Empty<string>();
            CustomRule2Options = Array.Empty<string>();
            CustomRule3Options = Array.Empty<string>();
            return;
        }

        var firstKeys = _seedResolver.GetCompatibleNextKeys(Array.Empty<ushort>());
        CustomRule1Options = _variantTable.GetOptions(firstKeys);
        if (!_variantTable.TryResolve(_selectedCustomRule1, out var first)
            || !firstKeys.Contains(first.SelectionKey))
        {
            ResetCustomSelection(ref _selectedCustomRule1, null, nameof(SelectedCustomRule1));
            ResetCustomSelection(ref _selectedCustomRule2, NoRuleOption, nameof(SelectedCustomRule2));
            ResetCustomSelection(ref _selectedCustomRule3, NoRuleOption, nameof(SelectedCustomRule3));
            CustomRule2Options = new[] { NoRuleOption };
            CustomRule3Options = new[] { NoRuleOption };
            return;
        }

        var firstPrefix = new[] { first.SelectionKey };
        var secondOptions = _variantTable.GetOptions(_seedResolver.GetCompatibleNextKeys(firstPrefix));
        CustomRule2Options = (_seedResolver.CanTerminateAfter(firstPrefix)
                ? new[] { NoRuleOption }.Concat(secondOptions)
                : secondOptions)
            .ToArray();
        if (_selectedCustomRule2 == NoRuleOption && CustomRule2Options.Contains(NoRuleOption))
        {
            ResetCustomSelection(ref _selectedCustomRule3, NoRuleOption, nameof(SelectedCustomRule3));
            CustomRule3Options = new[] { NoRuleOption };
            return;
        }
        if (!_variantTable.TryResolve(_selectedCustomRule2, out var second)
            || !CustomRule2Options.Contains(second.Display))
        {
            ResetCustomSelection(ref _selectedCustomRule2, null, nameof(SelectedCustomRule2));
            ResetCustomSelection(ref _selectedCustomRule3, NoRuleOption, nameof(SelectedCustomRule3));
            CustomRule3Options = Array.Empty<string>();
            return;
        }

        var secondPrefix = new[] { first.SelectionKey, second.SelectionKey };
        var thirdOptions = _variantTable.GetOptions(_seedResolver.GetCompatibleNextKeys(secondPrefix));
        CustomRule3Options = (_seedResolver.CanTerminateAfter(secondPrefix)
                ? new[] { NoRuleOption }.Concat(thirdOptions)
                : thirdOptions)
            .ToArray();
        if (_selectedCustomRule3 == NoRuleOption && CustomRule3Options.Contains(NoRuleOption)) return;
        if (!_variantTable.TryResolve(_selectedCustomRule3, out var third)
            || !CustomRule3Options.Contains(third.Display))
            ResetCustomSelection(ref _selectedCustomRule3,
                CustomRule3Options.Contains(NoRuleOption) ? NoRuleOption : null,
                nameof(SelectedCustomRule3));
    }

    private void ResetCustomSelection(ref string? field, string? value, string propertyName)
    {
        if (string.Equals(field, value, StringComparison.Ordinal)) return;
        field = value;
        OnPropertyChanged(propertyName);
    }

    private void UpdateFilteredOptions(string? input)
    {
        if (string.IsNullOrWhiteSpace(input) || input.StartsWith("未收录预设", StringComparison.Ordinal))
        {
            FilteredRulePresetOptions = _allPresetOptions;
            IsRulePresetDropDownOpen = false;
            return;
        }

        var keyword = input.Trim();
        var filtered = _allPresetOptions
            .Where(option => option.Contains(keyword, StringComparison.OrdinalIgnoreCase))
            .ToList();
        FilteredRulePresetOptions = filtered;
        IsRulePresetDropDownOpen = filtered.Count > 0
            && !_allPresetOptions.Any(option => option.Equals(keyword, StringComparison.OrdinalIgnoreCase));
    }
}
