using Nioh3AffixEditor.Infrastructure;
using Nioh3AffixEditor.Models;
using Nioh3AffixEditor.Services;
using System.Linq;

namespace Nioh3AffixEditor.ViewModels;

public sealed class EquipmentViewModel : ObservableObject
{
    private readonly ItemIdTable _itemIdTable;
    private readonly UnderworldSkillTable _underworldSkillTable;
    private readonly List<string> _allItemOptions;
    private readonly List<string> _allUnderworldSkillOptions;

    private string _itemIdText = "";
    private IReadOnlyList<string> _filteredItemOptions = Array.Empty<string>();
    private bool _isItemDropDownOpen;
    private string? _selectedItemOption;
    private bool _isApplyingItemSelection;
    private string _transmogIdText = "";
    private IReadOnlyList<string> _filteredTransmogOptions = Array.Empty<string>();
    private bool _isTransmogDropDownOpen;
    private string? _selectedTransmogOption;
    private bool _isApplyingTransmogSelection;
    private string _levelText = "";
    private string _equipPlusValueText = "";
    private string _qualityText = "";
    private string _underworldSkillIdText = "";
    private IReadOnlyList<string> _filteredUnderworldSkillOptions = Array.Empty<string>();
    private bool _isUnderworldSkillDropDownOpen;
    private string? _selectedUnderworldSkillOption;
    private bool _isApplyingUnderworldSkillSelection;
    private string _familiarityText = "";
    private bool _isUnderworld;
    private bool _isUpdatingFromData;

    public EquipmentViewModel(ItemIdTable itemIdTable, UnderworldSkillTable underworldSkillTable)
    {
        _itemIdTable = itemIdTable ?? throw new ArgumentNullException(nameof(itemIdTable));
        _underworldSkillTable = underworldSkillTable ?? throw new ArgumentNullException(nameof(underworldSkillTable));
        _allItemOptions = _itemIdTable.Options.ToList();
        _filteredItemOptions = _allItemOptions;
        _filteredTransmogOptions = _allItemOptions;
        _allUnderworldSkillOptions = _underworldSkillTable.Options.ToList();
        _filteredUnderworldSkillOptions = _allUnderworldSkillOptions;
    }

    public string ItemIdText
    {
        get => _itemIdText;
        set
        {
            if (SetProperty(ref _itemIdText, value))
            {
                if (_isUpdatingFromData || _isApplyingItemSelection)
                {
                    return;
                }

                if (_selectedItemOption is not null
                    && !string.Equals(_selectedItemOption, value, StringComparison.OrdinalIgnoreCase))
                {
                    _selectedItemOption = null;
                    OnPropertyChanged(nameof(SelectedItemOption));
                }

                UpdateFilteredItemOptions(value);
            }
        }
    }

    public IReadOnlyList<string> FilteredItemOptions
    {
        get => _filteredItemOptions;
        private set => SetProperty(ref _filteredItemOptions, value);
    }

    public bool IsItemDropDownOpen
    {
        get => _isItemDropDownOpen;
        set => SetProperty(ref _isItemDropDownOpen, value);
    }

    public string? SelectedItemOption
    {
        get => _selectedItemOption;
        set
        {
            if (SetProperty(ref _selectedItemOption, value) && !string.IsNullOrWhiteSpace(value))
            {
                _isApplyingItemSelection = true;
                try
                {
                    ItemIdText = _itemIdTable.TryResolveToInt16(value, out var itemId)
                        ? _itemIdTable.FormatForDisplay(itemId)
                        : value;
                    FilteredItemOptions = _allItemOptions;
                    IsItemDropDownOpen = false;
                }
                finally
                {
                    _isApplyingItemSelection = false;
                }
            }
        }
    }

    public string TransmogIdText
    {
        get => _transmogIdText;
        set
        {
            if (SetProperty(ref _transmogIdText, value))
            {
                if (_isUpdatingFromData || _isApplyingTransmogSelection)
                {
                    return;
                }

                if (_selectedTransmogOption is not null
                    && !string.Equals(_selectedTransmogOption, value, StringComparison.OrdinalIgnoreCase))
                {
                    _selectedTransmogOption = null;
                    OnPropertyChanged(nameof(SelectedTransmogOption));
                }

                UpdateFilteredTransmogOptions(value);
            }
        }
    }

    public IReadOnlyList<string> FilteredTransmogOptions
    {
        get => _filteredTransmogOptions;
        private set => SetProperty(ref _filteredTransmogOptions, value);
    }

    public bool IsTransmogDropDownOpen
    {
        get => _isTransmogDropDownOpen;
        set => SetProperty(ref _isTransmogDropDownOpen, value);
    }

    public string? SelectedTransmogOption
    {
        get => _selectedTransmogOption;
        set
        {
            if (SetProperty(ref _selectedTransmogOption, value) && !string.IsNullOrWhiteSpace(value))
            {
                _isApplyingTransmogSelection = true;
                try
                {
                    TransmogIdText = _itemIdTable.TryResolveToInt16(value, out var itemId)
                        ? _itemIdTable.FormatForDisplay(itemId)
                        : value;
                    FilteredTransmogOptions = _allItemOptions;
                    IsTransmogDropDownOpen = false;
                }
                finally
                {
                    _isApplyingTransmogSelection = false;
                }
            }
        }
    }

    public string LevelText
    {
        get => _levelText;
        set => SetProperty(ref _levelText, value);
    }

    public string QualityText
    {
        get => _qualityText;
        set => SetProperty(ref _qualityText, value);
    }

    public string EquipPlusValueText
    {
        get => _equipPlusValueText;
        set => SetProperty(ref _equipPlusValueText, value);
    }

    public string UnderworldSkillIdText
    {
        get => _underworldSkillIdText;
        set
        {
            if (SetProperty(ref _underworldSkillIdText, value))
            {
                if (_isUpdatingFromData || _isApplyingUnderworldSkillSelection)
                {
                    return;
                }

                if (_selectedUnderworldSkillOption is not null
                    && !string.Equals(_selectedUnderworldSkillOption, value, StringComparison.OrdinalIgnoreCase))
                {
                    _selectedUnderworldSkillOption = null;
                    OnPropertyChanged(nameof(SelectedUnderworldSkillOption));
                }

                UpdateFilteredUnderworldSkillOptions(value);
            }
        }
    }

    public IReadOnlyList<string> FilteredUnderworldSkillOptions
    {
        get => _filteredUnderworldSkillOptions;
        private set => SetProperty(ref _filteredUnderworldSkillOptions, value);
    }

    public bool IsUnderworldSkillDropDownOpen
    {
        get => _isUnderworldSkillDropDownOpen;
        set => SetProperty(ref _isUnderworldSkillDropDownOpen, value);
    }

    public string? SelectedUnderworldSkillOption
    {
        get => _selectedUnderworldSkillOption;
        set
        {
            if (SetProperty(ref _selectedUnderworldSkillOption, value) && !string.IsNullOrWhiteSpace(value))
            {
                _isApplyingUnderworldSkillSelection = true;
                try
                {
                    UnderworldSkillIdText = _underworldSkillTable.TryResolveToId(value, out var skillId)
                        ? _underworldSkillTable.FormatForDisplay(skillId)
                        : value;
                    FilteredUnderworldSkillOptions = _allUnderworldSkillOptions;
                    IsUnderworldSkillDropDownOpen = false;
                }
                finally
                {
                    _isApplyingUnderworldSkillSelection = false;
                }
            }
        }
    }

    public string FamiliarityText
    {
        get => _familiarityText;
        set => SetProperty(ref _familiarityText, value);
    }

    public bool IsUnderworld
    {
        get => _isUnderworld;
        set => SetProperty(ref _isUnderworld, value);
    }

    public bool TryToData(out EquipmentData data, out string? error)
    {
        error = null;
        data = default!;

        if (!_itemIdTable.TryResolveToInt16(ItemIdText, out var itemId))
        {
            error = "Invalid ItemId.";
            return false;
        }

        if (!_itemIdTable.TryResolveToInt16(TransmogIdText, out var transmogId))
        {
            error = "Invalid TransmogId.";
            return false;
        }

        if (!short.TryParse(LevelText, out var level) || level < 0)
        {
            error = "Invalid Level.";
            return false;
        }

        if (!byte.TryParse(EquipPlusValueText, out var equipPlusValue))
        {
            error = "Invalid EquipPlusValue.";
            return false;
        }

        if (!int.TryParse(QualityText, out var quality) || quality < 0)
        {
            error = "Invalid Quality.";
            return false;
        }

        if (!_underworldSkillTable.TryResolveToId(UnderworldSkillIdText, out var underworldSkillId))
        {
            error = "Invalid UnderworldSkillId.";
            return false;
        }

        if (!int.TryParse(FamiliarityText, out var familiarity) || familiarity < 0)
        {
            error = "Invalid Familiarity.";
            return false;
        }

        data = new EquipmentData(
            itemId,
            transmogId,
            level,
            equipPlusValue,
            quality,
            underworldSkillId,
            familiarity,
            IsUnderworld
        );
        return true;
    }

    private void UpdateFilteredItemOptions(string? input)
    {
        var (options, isOpen) = FilterOptions(_allItemOptions, input);
        FilteredItemOptions = options;
        IsItemDropDownOpen = isOpen;
    }

    private void UpdateFilteredTransmogOptions(string? input)
    {
        var (options, isOpen) = FilterOptions(_allItemOptions, input);
        FilteredTransmogOptions = options;
        IsTransmogDropDownOpen = isOpen;
    }

    private static (IReadOnlyList<string> Options, bool IsOpen) FilterOptions(
        IReadOnlyList<string> allOptions,
        string? input)
    {
        if (ShouldBypassTextSearch(input))
        {
            return (allOptions, false);
        }

        var keyword = input!.Trim();
        var filtered = allOptions
            .Where(option => option.Contains(keyword, StringComparison.OrdinalIgnoreCase))
            .ToList();
        var isExactOption = allOptions.Any(option => option.Equals(keyword, StringComparison.OrdinalIgnoreCase));
        return (filtered, !isExactOption && filtered.Count > 0);
    }

    private void UpdateFilteredUnderworldSkillOptions(string? input)
    {
        var (options, isOpen) = FilterOptions(_allUnderworldSkillOptions, input);
        FilteredUnderworldSkillOptions = options;
        IsUnderworldSkillDropDownOpen = isOpen;
    }

    private static bool ShouldBypassTextSearch(string? input)
    {
        if (string.IsNullOrWhiteSpace(input))
        {
            return true;
        }

        var trimmed = input.Trim();
        if (trimmed == "-")
        {
            return true;
        }

        if (LooksLikeDisplayWithId(trimmed))
        {
            return true;
        }

        return int.TryParse(trimmed, out _);
    }

    private static bool LooksLikeDisplayWithId(string text)
    {
        var open = text.LastIndexOf('(');
        var close = text.LastIndexOf(')');
        if (open < 0 || close != text.Length - 1 || close <= open)
        {
            return false;
        }

        return int.TryParse(text.Substring(open + 1, close - open - 1).Trim(), out _);
    }

    private void ResetUnderworldSkillOptions()
    {
        FilteredUnderworldSkillOptions = _allUnderworldSkillOptions;
        IsUnderworldSkillDropDownOpen = false;
        SelectedUnderworldSkillOption = null;
    }

    private void ResetItemOptions()
    {
        FilteredItemOptions = _allItemOptions;
        IsItemDropDownOpen = false;
        SelectedItemOption = null;
        FilteredTransmogOptions = _allItemOptions;
        IsTransmogDropDownOpen = false;
        SelectedTransmogOption = null;
    }

    public void SetFromData(EquipmentData data)
    {
        _isUpdatingFromData = true;
        try
        {
            // Editable ComboBox invariant: reset selection before assigning Text.
            ResetItemOptions();
            ResetUnderworldSkillOptions();

            ItemIdText = _itemIdTable.FormatForDisplay(data.ItemId);
            TransmogIdText = _itemIdTable.FormatForDisplay(data.TransmogId);
            LevelText = data.Level.ToString();
            EquipPlusValueText = data.EquipPlusValue.ToString();
            QualityText = data.Quality.ToString();
            UnderworldSkillIdText = _underworldSkillTable.FormatForDisplay(data.UnderworldSkillId);
            FamiliarityText = data.Familiarity.ToString();
            IsUnderworld = data.IsUnderworld;
        }
        finally
        {
            _isUpdatingFromData = false;
        }
    }
}
