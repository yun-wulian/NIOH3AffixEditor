using Nioh3AffixEditor.Infrastructure;
using Nioh3AffixEditor.Models;

namespace Nioh3AffixEditor.ViewModels;

public sealed class ScrollViewModel : ObservableObject
{
    private string _qualityText = "";

    public string QualityText
    {
        get => _qualityText;
        set => SetProperty(ref _qualityText, value);
    }

    public bool TryToData(out ScrollData data, out string? error)
    {
        data = default!;
        error = null;

        if (!byte.TryParse(QualityText, out var quality))
        {
            error = "Invalid Scroll Quality.";
            return false;
        }

        data = new ScrollData(quality);
        return true;
    }

    public void SetFromData(ScrollData data)
    {
        QualityText = data.Quality.ToString();
    }
}
