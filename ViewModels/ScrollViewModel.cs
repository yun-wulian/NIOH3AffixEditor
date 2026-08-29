using Nioh3AffixEditor.Infrastructure;
using Nioh3AffixEditor.Models;
using Nioh3AffixEditor.Services;

namespace Nioh3AffixEditor.ViewModels;

public sealed class ScrollViewModel : ObservableObject
{
    private readonly ScrollRulePresetTable _presetTable;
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
    private ScrollData? _currentData;
    private bool _isUpdating;

    public ScrollViewModel(ScrollRulePresetTable presetTable)
    {
        _presetTable = presetTable ?? throw new ArgumentNullException(nameof(presetTable));
        _allPresetOptions = presetTable.Options.ToList();
        _filteredRulePresetOptions = _allPresetOptions;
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
        var preset = _presetTable.FindExact(
            data.RulePresetId, data.RulePresetCopyId, data.RuleParameterCode, data.RuleFlags,
            data.MissionVariant, data.TerrainCode);
        _selectedPreset = preset;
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
