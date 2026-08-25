using System.Net;
using System.Net.Http;
using System.IO;
using System.Reflection;
using System.Text.RegularExpressions;

namespace Nioh3AffixEditor.Services;

public sealed partial class UpdateCheckService
{
    public static readonly Uri PublicPostUri = new("https://www.caimogu.cc/post/2309457.html");

    private const int MaxResponseCharacters = 2_000_000;

    private readonly HttpClient _httpClient;
    private readonly UpdateCacheStore _cacheStore;

    public UpdateCheckService(HttpClient httpClient, UpdateCacheStore cacheStore)
    {
        _httpClient = httpClient ?? throw new ArgumentNullException(nameof(httpClient));
        _cacheStore = cacheStore ?? throw new ArgumentNullException(nameof(cacheStore));
    }

    public async Task<UpdateCheckResult> CheckAsync(CancellationToken cancellationToken)
    {
        var localVersion = GetLocalVersion();

        try
        {
            using var request = new HttpRequestMessage(HttpMethod.Get, PublicPostUri);
            request.Headers.UserAgent.ParseAdd(
                $"Nioh3AffixEditor/{localVersion.Major}.{localVersion.Minor}.{localVersion.Build}");
            request.Headers.Accept.ParseAdd("text/html,application/xhtml+xml");

            using var response = await _httpClient.SendAsync(
                request,
                HttpCompletionOption.ResponseHeadersRead,
                cancellationToken);
            response.EnsureSuccessStatusCode();

            var html = await response.Content.ReadAsStringAsync(cancellationToken);
            if (html.Length > MaxResponseCharacters)
            {
                throw new InvalidDataException("Update page is unexpectedly large.");
            }

            var announcements = ParseAnnouncements(html);
            if (announcements.Count == 0)
            {
                throw new InvalidDataException("No version announcements were found on the update page.");
            }

            SaveCache(announcements);
            return BuildResult(localVersion, announcements, error: null);
        }
        catch (Exception ex) when (ex is HttpRequestException
            or InvalidDataException
            or OperationCanceledException
            or RegexMatchTimeoutException)
        {
            var cachedAnnouncements = LoadCachedAnnouncements();
            if (ex is OperationCanceledException
                && cancellationToken.IsCancellationRequested
                && cachedAnnouncements.Count == 0)
            {
                throw;
            }

            var error = $"Online update check failed: {ex.Message}";
            return BuildResult(localVersion, cachedAnnouncements, error);
        }
    }

    internal static IReadOnlyList<UpdateAnnouncement> ParseAnnouncements(string html)
    {
        if (string.IsNullOrWhiteSpace(html))
        {
            return Array.Empty<UpdateAnnouncement>();
        }

        var byVersion = new Dictionary<Version, UpdateAnnouncement>();
        foreach (Match paragraphMatch in ParagraphRegex().Matches(html))
        {
            var text = NormalizeHtmlText(paragraphMatch.Groups["content"].Value);
            var announcementMatch = AnnouncementRegex().Match(text);
            if (!announcementMatch.Success
                || !TryParseNormalizedVersion(announcementMatch.Groups["version"].Value, out var version))
            {
                continue;
            }

            var announcementText = announcementMatch.Groups["text"].Value.Trim();
            if (announcementText.Length == 0)
            {
                continue;
            }

            byVersion[version] = new UpdateAnnouncement(
                version,
                announcementMatch.Groups["version"].Value,
                announcementText);
        }

        return byVersion.Values.OrderBy(entry => entry.Version).ToArray();
    }

    private static string NormalizeHtmlText(string htmlFragment)
    {
        var withLineBreaks = BreakRegex().Replace(htmlFragment, "\n");
        var withoutTags = TagRegex().Replace(withLineBreaks, string.Empty);
        var decoded = WebUtility.HtmlDecode(withoutTags).Replace('\u00A0', ' ');
        return WhitespaceRegex().Replace(decoded, " ").Trim();
    }

    private static bool TryParseNormalizedVersion(string raw, out Version version)
    {
        version = new Version(0, 0, 0, 0);
        if (!Version.TryParse(raw.Trim(), out var parsed))
        {
            return false;
        }

        version = new Version(
            parsed.Major,
            parsed.Minor,
            Math.Max(parsed.Build, 0),
            Math.Max(parsed.Revision, 0));
        return true;
    }

    private static Version GetLocalVersion()
    {
        var version = Assembly.GetExecutingAssembly().GetName().Version ?? new Version(0, 0, 0, 0);
        return new Version(
            version.Major,
            version.Minor,
            Math.Max(version.Build, 0),
            Math.Max(version.Revision, 0));
    }

    private static UpdateCheckResult BuildResult(
        Version localVersion,
        IReadOnlyList<UpdateAnnouncement> announcements,
        string? error)
    {
        var latest = announcements.OrderByDescending(entry => entry.Version).FirstOrDefault();
        var newerAnnouncements = announcements
            .Where(entry => entry.Version > localVersion)
            .OrderBy(entry => entry.Version)
            .Select(entry => $"{entry.VersionRaw}：{entry.Text}")
            .ToArray();

        return new UpdateCheckResult
        {
            LocalVersion = localVersion,
            RemoteVersion = latest?.Version,
            RemoteVersionRaw = latest?.VersionRaw,
            RemoteAnnouncementsText = newerAnnouncements.Length == 0
                ? null
                : string.Join(Environment.NewLine, newerAnnouncements),
            RemoteAnnouncementText = latest?.Text,
            LatestAnnouncementVersionRaw = latest?.VersionRaw,
            LatestAnnouncementText = latest?.Text,
            Error = error,
            PostUri = PublicPostUri,
        };
    }

    private void SaveCache(IReadOnlyList<UpdateAnnouncement> announcements)
    {
        var latest = announcements.OrderByDescending(entry => entry.Version).First();
        _cacheStore.Save(new UpdateCache
        {
            LastCheckedUtc = DateTimeOffset.UtcNow,
            RemoteVersionRaw = latest.VersionRaw,
            RemoteAnnouncementText = latest.Text,
            LatestAnnouncementVersionRaw = latest.VersionRaw,
            LatestAnnouncementText = latest.Text,
            Announcements = announcements
                .Select(entry => new UpdateAnnouncementCacheEntry
                {
                    VersionRaw = entry.VersionRaw,
                    Text = entry.Text,
                })
                .ToList(),
        });
    }

    private IReadOnlyList<UpdateAnnouncement> LoadCachedAnnouncements()
    {
        var cache = _cacheStore.Load();
        var cachedEntries = cache.Announcements ?? new List<UpdateAnnouncementCacheEntry>();
        var announcements = new List<UpdateAnnouncement>();

        foreach (var entry in cachedEntries)
        {
            if (TryParseNormalizedVersion(entry.VersionRaw, out var version)
                && !string.IsNullOrWhiteSpace(entry.Text))
            {
                announcements.Add(new UpdateAnnouncement(version, entry.VersionRaw, entry.Text.Trim()));
            }
        }

        if (announcements.Count == 0
            && TryParseNormalizedVersion(
                cache.LatestAnnouncementVersionRaw ?? cache.RemoteVersionRaw ?? string.Empty,
                out var fallbackVersion))
        {
            var fallbackText = cache.LatestAnnouncementText ?? cache.RemoteAnnouncementText;
            if (!string.IsNullOrWhiteSpace(fallbackText))
            {
                announcements.Add(new UpdateAnnouncement(
                    fallbackVersion,
                    cache.LatestAnnouncementVersionRaw ?? cache.RemoteVersionRaw!,
                    fallbackText.Trim()));
            }
        }

        return announcements
            .GroupBy(entry => entry.Version)
            .Select(group => group.Last())
            .OrderBy(entry => entry.Version)
            .ToArray();
    }

    [GeneratedRegex(@"<p\b[^>]*>(?<content>.*?)</p>", RegexOptions.IgnoreCase | RegexOptions.Singleline)]
    private static partial Regex ParagraphRegex();

    [GeneratedRegex(@"^(?<version>\d+\.\d+(?:\.\d+){0,2})\s*[:：]\s*-{3}(?<text>.*?)-{3}\s*$", RegexOptions.Singleline)]
    private static partial Regex AnnouncementRegex();

    [GeneratedRegex(@"<br\s*/?>", RegexOptions.IgnoreCase)]
    private static partial Regex BreakRegex();

    [GeneratedRegex(@"<[^>]+>", RegexOptions.Singleline)]
    private static partial Regex TagRegex();

    [GeneratedRegex(@"\s+")]
    private static partial Regex WhitespaceRegex();
}

internal sealed record UpdateAnnouncement(Version Version, string VersionRaw, string Text);
