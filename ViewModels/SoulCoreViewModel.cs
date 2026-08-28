using Nioh3AffixEditor.Infrastructure;
using Nioh3AffixEditor.Models;

namespace Nioh3AffixEditor.ViewModels;

public sealed class SoulCoreViewModel : ObservableObject
{
    private string _equipPlusValueText = "";
    private string _qualityText = "";

    public string EquipPlusValueText
    {
        get => _equipPlusValueText;
        set => SetProperty(ref _equipPlusValueText, value);
    }

    public string QualityText
    {
        get => _qualityText;
        set => SetProperty(ref _qualityText, value);
    }

    public bool TryToData(out SoulCoreData data, out string? error)
    {
        data = default!;
        error = null;

        if (!byte.TryParse(EquipPlusValueText, out var equipPlusValue))
        {
            error = "Invalid Soul Core Plus Value.";
            return false;
        }
        if (!int.TryParse(QualityText, out var quality) || quality < 0)
        {
            error = "Invalid Soul Core Quality.";
            return false;
        }

        data = new SoulCoreData(equipPlusValue, quality);
        return true;
    }

    public void SetFromData(SoulCoreData data)
    {
        EquipPlusValueText = data.EquipPlusValue.ToString();
        QualityText = data.Quality.ToString();
    }
}
