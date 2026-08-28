using Nioh3AffixEditor.Infrastructure;
using Nioh3AffixEditor.Models;

namespace Nioh3AffixEditor.ViewModels;

public sealed class ScrollViewModel : ObservableObject
{
    private string _qualityText = "";
    private string _challengeCountText = "";

    public string QualityText
    {
        get => _qualityText;
        set => SetProperty(ref _qualityText, value);
    }

    public string ChallengeCountText
    {
        get => _challengeCountText;
        set => SetProperty(ref _challengeCountText, value);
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
        if (!byte.TryParse(ChallengeCountText, out var challengeCount))
        {
            error = "Invalid Scroll Challenge Count.";
            return false;
        }
        data = new ScrollData(quality, challengeCount);
        return true;
    }

    public void SetFromData(ScrollData data)
    {
        QualityText = data.Quality.ToString();
        ChallengeCountText = data.ChallengeCount.ToString();
    }
}
