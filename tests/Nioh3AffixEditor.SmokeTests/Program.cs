using Nioh3AffixEditor.Models;
using Nioh3AffixEditor.Engine;
using Nioh3AffixEditor.Services;
using Nioh3AffixEditor.ViewModels;
using System.Net;
using System.Reflection;
using System.Text;

static void Require(bool condition, string message)
{
    if (!condition)
    {
        throw new InvalidOperationException(message);
    }
}

var resources = typeof(ItemIdTable).Assembly.GetManifestResourceNames();
var embeddedNameTableCount = resources.Count(name => name.StartsWith("Nioh3AffixEditor.Resources.", StringComparison.Ordinal));
var applicationVersion = typeof(ItemIdTable).Assembly.GetName().Version;
Require(applicationVersion == new Version(1, 1, 0, 0), $"Unexpected application version: {applicationVersion}");
var informationalVersion = typeof(ItemIdTable).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion;
Require(informationalVersion == "1.1.0", $"Unexpected informational version: {informationalVersion}");

// The public repository intentionally ships without name-table resources.
// Numeric editing must remain fully functional when all optional tables are absent.
var items = ItemIdTable.Empty();
var skills = UnderworldSkillTable.Empty();
Require(items.Count == 0 && items.Options.Count == 0, "Empty item table exposed options");
Require(skills.Options.Count == 0, "Empty skill table exposed options");
Require(items.TryResolveToInt16("54315", out var armorId), "Unsigned armor ID did not parse");
Require(items.TryResolveToInt16("1443", out var weaponId), "Unsigned weapon ID did not parse");

const string scrollPresetCsv = """
name,preset_id,preset_copy_id,parameter_code,flags,mission_variant,terrain_code,rule1,rule2,rule3
Preset A,0x01E6,0x01E6,0x132E29AA,0x06800080,0x00004F6A,0x02AEB242,Rule A1,Rule A2,Rule A3
Preset B,0x0238,0x0238,0x132E29AA,0x0F800084,0x00004BAD,0x0971DC44,Rule B1,Rule B2,Rule B3
""";
var scrollPresets = ScrollRulePresetTable.LoadFromCsv(new StringReader(scrollPresetCsv));
Require(scrollPresets.Options.Count == 2, "Scroll preset CSV did not load both options");
var scrollVm = new ScrollViewModel(scrollPresets);
var knownScroll = new ScrollData(4, 8, 0x01E6, 0x01E6, 0x132E29AA, 0x06800080, 0x00004F6A, 0x02AEB242);
scrollVm.SetFromData(knownScroll);
Require(scrollVm.Rule1Text == "Rule A1", "Known scroll preset did not resolve");
scrollVm.SelectedRulePresetOption = scrollPresets.Options.Single(x => x.StartsWith("Preset B", StringComparison.Ordinal));
Require(scrollVm.TryToData(out var changedScroll, out var scrollError), scrollError ?? "Selected scroll preset did not parse");
Require(changedScroll.RulePresetId == 0x0238
    && changedScroll.RuleFlags == 0x0F800084
    && changedScroll.MissionVariant == 0x00004BAD
    && changedScroll.TerrainCode == 0x0971DC44,
    "Selected scroll preset fields did not round-trip");
var unknownScroll = new ScrollData(3, 5, 0x0777, 0x0777, 0xDEADBEEF, 0x12345678, 0x11223344, 0x55667788);
scrollVm.SetFromData(unknownScroll);
scrollVm.QualityText = "4";
Require(scrollVm.TryToData(out var preservedScroll, out scrollError), scrollError ?? "Unknown scroll preset was not preserved");
Require(preservedScroll.Quality == 4
    && preservedScroll.RulePresetId == unknownScroll.RulePresetId
    && preservedScroll.RuleParameterCode == unknownScroll.RuleParameterCode
    && preservedScroll.RuleFlags == unknownScroll.RuleFlags
    && preservedScroll.MissionVariant == unknownScroll.MissionVariant
    && preservedScroll.TerrainCode == unknownScroll.TerrainCode,
    "Editing scroll basics overwrote an unknown special-rule header");

var scrollVariants = ScrollRuleVariantTable.LoadDefault();
Require(scrollVariants.Options.Count == 276, "Complete scroll-rule variants did not load");
Require(scrollVariants.TryResolve("自动发动（斥风符）60秒 | 点数 +3", out var automaticVariant)
    && automaticVariant.SelectionKey == 0x634C, "Automatic activation target did not resolve");
Require(scrollVariants.TryResolve("一难横行（手甲钩）+50% | 点数 -2", out var ichinanVariant)
    && ichinanVariant.SelectionKey == 0xF03E, "Ichinan target did not resolve");
var seedResolver = ScrollRuleSeedResolver.LoadDefault();
Require(seedResolver.CandidateCount == 301, "Scroll-rule candidate table did not load");
var environmentPresets = ScrollEnvironmentPresetTable.LoadDefault();
Require(environmentPresets.Options.Count == 13, "Scroll environment presets did not load");
var enemyCombinations = ScrollEnemyCombinationTable.LoadDefault();
Require(enemyCombinations.Count == 137022, "Complete enemy-combination catalog did not load");
const string rankedEnemyCsv = """
seed,enemy1,enemy2,enemy3,hash1,hash2,hash3
0x00000003,甲,乙,目标,0x1,0x2,0x3
0x00000002,甲,目标,,0x1,0x3,0x0
0x00000001,目标,甲,,0x3,0x1,0x0
0x00000004,甲,目标,乙,0x1,0x3,0x2
""";
var rankedEnemyTable = ScrollEnemyCombinationTable.LoadFromCsv(new StringReader(rankedEnemyCsv));
var rankedEnemyOptions = rankedEnemyTable.Search("目标", 10);
Require(rankedEnemyOptions[0].StartsWith("目标／甲", StringComparison.Ordinal)
    && rankedEnemyOptions[1].StartsWith("甲／目标", StringComparison.Ordinal)
    && rankedEnemyOptions[2].EndsWith("(0x00000004)", StringComparison.Ordinal)
    && rankedEnemyOptions[3].EndsWith("(0x00000003)", StringComparison.Ordinal),
    "Enemy search did not rank fewer enemies and earlier matches first");
var yanagiOptions = enemyCombinations.Search("柳生宗矩 小海坊主 古笼火");
var yanagiOption = yanagiOptions.Single();
Require(enemyCombinations.TryResolve(yanagiOption, out var yanagiCombination),
    "Search result did not resolve to an enemy combination");
var enemyCombinationVm = new ScrollViewModel(
    scrollPresets, scrollVariants, seedResolver, environmentPresets, enemyCombinations);
enemyCombinationVm.SetFromData(knownScroll);
enemyCombinationVm.EnemyCombinationText = "柳生宗矩 小海坊主 古笼火";
enemyCombinationVm.SelectedEnemyCombinationOption = yanagiOption;
Require(enemyCombinationVm.TryToData(out var enemyCombinationScroll, out scrollError)
    && enemyCombinationScroll.TerrainCode == yanagiCombination.Seed,
    scrollError ?? "Selected enemy combination did not apply its representative seed");
var enemySeedDecoder = ScrollEnemySeedDecoder.LoadDefault();
Require(enemySeedDecoder.TryDecodeDisplayedNameHashes(0x0971DC44, 3, out var displayedEnemies)
    && displayedEnemies.SequenceEqual(new uint[] { 0x0066E9DE, 0x004852EA, 0x00486512 }),
    "Enemy display ordering did not reproduce 柳生宗矩／小海坊主／古笼火");
foreach (var environment in environmentPresets.Presets)
{
    Require(ScrollEnvironmentSeedDecoder.Decode(environment.SourceSeed) == environment.EnvironmentKey,
        $"Environment decoder did not reproduce {environment.Name}");
    if (environment.EnemyNameHashes.Count > 0)
    {
        Require(enemySeedDecoder.Matches(environment.SourceSeed, 3, environment.EnemyNameHashes),
            $"Enemy selector did not reproduce {environment.Name}");
    }
}
Require(ScrollEnvironmentSeedDecoder.Decode(0x0001EF2F) == 0x2C7D,
    "Environment decoder did not reproduce the observed mismatched enemy seed");
var yanagiEnvironment = environmentPresets.Presets.Single(
    preset => preset.Enemies == "柳生宗矩／小海坊主／古笼火");
Require(seedResolver.Matches(
        yanagiEnvironment.SourceSeed,
        new ushort[] { 0xA47F, 0x7878, 0x4839 },
        yanagiEnvironment.ExcludedSelectionKeys),
    "Captured environment exclusions did not reproduce its original rules");
Require(!enemySeedDecoder.Matches(0x0131A05C, 3, yanagiEnvironment.EnemyNameHashes),
    "Enemy selector accepted the known grass-cutter mismatch");
Require(seedResolver.Matches(0x0785446C, new ushort[] { 0x2141 }),
    "Known preferred-drop seed did not reproduce the game result");
Require(seedResolver.TryResolve(new ushort[] { 0x2141 }, out var preferredDropSeed, out var seedError)
    && seedResolver.Matches(preferredDropSeed, new ushort[] { 0x2141 }),
    seedError ?? "Preferred-drop seed search failed");
Require(seedResolver.Matches(0x02C4F15C, new ushort[] { 0x634C, 0xF03E }),
    "Known automatic/Ichinan seed did not reproduce the game result");
Require(seedResolver.TryResolve(new ushort[] { 0x634C, 0xF03E }, out var resolvedTerrainSeed, out seedError),
    seedError ?? "Automatic/Ichinan seed search failed");
Require(seedResolver.Matches(resolvedTerrainSeed, new ushort[] { 0x634C, 0xF03E }),
    "Resolved terrain seed did not reproduce the requested rules");
Require(seedResolver.TryResolve(
        new ushort[] { 0x634C, 0xF03E }, yanagiEnvironment.ExcludedSelectionKeys,
        yanagiEnvironment.EnvironmentKey, out var resolvedJointSeed, out seedError),
    seedError ?? "Joint rule/environment seed search failed");
Require(seedResolver.Matches(
        resolvedJointSeed, new ushort[] { 0x634C, 0xF03E },
        yanagiEnvironment.ExcludedSelectionKeys)
    && ScrollEnvironmentSeedDecoder.Matches(
        resolvedJointSeed, yanagiEnvironment.EnvironmentKey),
    "Joint seed did not reproduce both the requested rules and enemy environment");
var customScrollVm = new ScrollViewModel(
    scrollPresets, scrollVariants, seedResolver, environmentPresets);
customScrollVm.SetFromData(knownScroll);
customScrollVm.UseCustomRules = true;
Require(customScrollVm.CustomRule1Options.Contains(automaticVariant.Display),
    "Compatible first-rule list omitted automatic activation");
customScrollVm.SelectedCustomRule1 = automaticVariant.Display;
Require(customScrollVm.CustomRule2Options.Contains(ichinanVariant.Display)
    && !customScrollVm.CustomRule2Options.Contains(automaticVariant.Display),
    "Second-rule list did not apply direction, duplicate, and conflict filtering");
customScrollVm.SelectedCustomRule2 = ichinanVariant.Display;
Require(customScrollVm.CustomRule3Options.Contains("（无）"),
    "Third-rule list did not expose termination when the rank budget reached zero");
customScrollVm.SelectedCustomRule3 = "（无）";
Require(customScrollVm.TryToData(out var customScroll, out scrollError),
    scrollError ?? "Custom scroll rules did not build");
Require(customScroll.RulePresetId == 0x01C6
    && customScroll.RulePresetCopyId == 0x01C6
    && customScroll.RuleParameterCode == 0x132E29AA
    && customScroll.RuleFlags == 0x0F800080
    && customScroll.MissionVariant == 0x000044DE
    && seedResolver.Matches(customScroll.TerrainCode, new ushort[] { 0x634C, 0xF03E }),
    "Custom scroll header did not use the default base and resolved terrain seed");
customScrollVm.SetFromData(customScroll);
Require(customScrollVm.UseCustomRules
    && customScrollVm.Rule1Text == automaticVariant.Display
    && customScrollVm.Rule2Text == ichinanVariant.Display,
    "Refresh lost the just-generated custom rule selection");

var armorDisplay = items.FormatForDisplay(armorId);
var weaponDisplay = items.FormatForDisplay(weaponId);
Require(armorDisplay == "54315", $"Unexpected resource-free armor display: {armorDisplay}");
Require(weaponDisplay == "1443", $"Unexpected resource-free weapon display: {weaponDisplay}");
Require(items.TryResolveToInt16(armorDisplay, out var parsedArmorId) && parsedArmorId == armorId, "Armor display did not round-trip");

var equipment = new EquipmentData(armorId, weaponId, 42, 0, 0, 1542, 0, true);
var vm = new EquipmentViewModel(items, skills);
vm.SetFromData(equipment);
Require(vm.ItemIdText == armorDisplay && vm.TransmogIdText == weaponDisplay, "Initial equipment display mismatch");
Require(vm.TryToData(out var selectedEquipment, out var error), error ?? "Selected equipment did not parse");
Require(selectedEquipment.ItemId == armorId && selectedEquipment.TransmogId == weaponId, "Selected item IDs did not round-trip");

var filteredCollectionNotifications = 0;
vm.PropertyChanged += (_, eventArgs) =>
{
    if (eventArgs.PropertyName is nameof(vm.FilteredItemOptions)
        or nameof(vm.FilteredTransmogOptions)
        or nameof(vm.FilteredUnderworldSkillOptions))
    {
        filteredCollectionNotifications++;
    }
};

vm.SetFromData(selectedEquipment);
vm.SetFromData(selectedEquipment);
Require(vm.ItemIdText == armorDisplay && vm.TransmogIdText == weaponDisplay, "Programmatic refresh cleared ComboBox text");
Require(vm.FilteredItemOptions.Count == 0, "Resource-free refresh introduced item options");
Require(vm.FilteredTransmogOptions.Count == 0, "Resource-free refresh introduced transmog options");
Require(filteredCollectionNotifications == 0, $"Programmatic refresh rebuilt filtered collections {filteredCollectionNotifications} times");

var fakeEngine = new FakeAffixEngine(selectedEquipment);
var mainVm = new MainViewModel(
    new UpdateCheckService(new HttpClient(), new UpdateCacheStore(Path.Combine(Path.GetTempPath(), "Nioh3AffixEditor-SmokeTests", "update_cache.json"))),
    fakeEngine,
    new ProcessDiscoveryService());
mainVm.Equipment.SetFromData(selectedEquipment);
mainVm.ApplyEquipmentCommand.Execute(null);
Require(fakeEngine.WriteEquipmentCount == 1, "Apply equipment did not write exactly once");
Require(fakeEngine.ReadEquipmentCount == 0, "Apply equipment performed a redundant immediate read");

var cachePath = Path.Combine(
    Path.GetTempPath(),
    "Nioh3AffixEditor-SmokeTests",
    $"update_cache_{Guid.NewGuid():N}.json");
try
{
    const string updateHtml = """
        <html><body>
        <p>1.0.4:---旧版本---</p>
        <p><strong>1.1.0:---当前版本---</strong></p>
        <p>1.1.1:---未来版本&amp;修复---</p>
        </body></html>
        """;
    using var onlineClient = new HttpClient(new StaticResponseHandler(updateHtml));
    var updateService = new UpdateCheckService(onlineClient, new UpdateCacheStore(cachePath));
    var updateResult = await updateService.CheckAsync(CancellationToken.None);
    Require(updateResult.LocalVersion == new Version(1, 1, 0, 0), $"Update service read the wrong local version: {updateResult.LocalVersion}");
    Require(updateResult.RemoteVersion == new Version(1, 1, 1, 0) && updateResult.HasUpdate, "Newer post version was not recognized");
    Require(updateResult.RemoteVersionRaw == "1.1.1", $"Unexpected remote version text: {updateResult.RemoteVersionRaw}");
    Require(updateResult.RemoteAnnouncementsText == "1.1.1：未来版本&修复", $"Unexpected update announcement: {updateResult.RemoteAnnouncementsText}");
    Require(updateResult.Error is null, $"Simulated online check returned an error: {updateResult.Error}");
    Require(updateResult.PostUri == UpdateCheckService.PublicPostUri, "Update result points to the wrong post");

    using var offlineClient = new HttpClient(new FailingResponseHandler());
    var cachedService = new UpdateCheckService(offlineClient, new UpdateCacheStore(cachePath));
    var cachedResult = await cachedService.CheckAsync(CancellationToken.None);
    Require(cachedResult.RemoteVersion == updateResult.RemoteVersion && cachedResult.HasUpdate, "Cached update result was not used offline");
    Require(!string.IsNullOrWhiteSpace(cachedResult.Error), "Offline cache fallback did not report the network error");

    using var canceledClient = new HttpClient(new CanceledResponseHandler());
    var canceledService = new UpdateCheckService(canceledClient, new UpdateCacheStore(cachePath));
    using var canceledSource = new CancellationTokenSource();
    canceledSource.Cancel();
    var canceledResult = await canceledService.CheckAsync(canceledSource.Token);
    Require(canceledResult.RemoteVersion == updateResult.RemoteVersion, "Timed-out update check did not use cached data");
}
finally
{
    if (File.Exists(cachePath))
    {
        File.Delete(cachePath);
    }
}

string? liveRemoteVersion = null;
if (args.Contains("--live-update", StringComparer.OrdinalIgnoreCase))
{
    var liveCachePath = Path.Combine(
        Path.GetTempPath(),
        "Nioh3AffixEditor-SmokeTests",
        $"live_update_cache_{Guid.NewGuid():N}.json");
    try
    {
        using var liveClient = new HttpClient { Timeout = TimeSpan.FromSeconds(15) };
        var liveService = new UpdateCheckService(liveClient, new UpdateCacheStore(liveCachePath));
        var liveResult = await liveService.CheckAsync(CancellationToken.None);
        Require(liveResult.Error is null, $"Live update check failed: {liveResult.Error}");
        Require(liveResult.RemoteVersion is not null, "Live update page contained no recognizable version");
        Require(liveResult.PostUri == UpdateCheckService.PublicPostUri, "Live update result points to the wrong post");
        liveRemoteVersion = liveResult.RemoteVersionRaw;
    }
    finally
    {
        if (File.Exists(liveCachePath))
        {
            File.Delete(liveCachePath);
        }
    }
}

Console.WriteLine($"PASS version={applicationVersion} embeddedNameTables={embeddedNameTableCount} scrollSeed=0x{resolvedTerrainSeed:X8} resourceFreeOptions=0 filteredRefreshes={filteredCollectionNotifications} updateParser=pass cacheFallback=pass liveRemote={liveRemoteVersion ?? "not-run"}");

sealed class FakeAffixEngine(EquipmentData equipment) : IAffixEngine
{
    public string Name => "SmokeTest";
    public bool IsAttached => true;
    public ProcessInfo? AttachedProcess => null;
    public bool IsCaptureEnabled => true;
    public ulong? EquipmentBaseAddress => 0x1234;
    public int ReadEquipmentCount { get; private set; }
    public int WriteEquipmentCount { get; private set; }

    public Task AttachAsync(ProcessInfo process, CancellationToken cancellationToken) => Task.CompletedTask;
    public Task DetachAsync(CancellationToken cancellationToken) => Task.CompletedTask;
    public Task EnableCaptureAsync(CancellationToken cancellationToken) => Task.CompletedTask;
    public Task DisableCaptureAsync(CancellationToken cancellationToken) => Task.CompletedTask;
    public Task<IReadOnlyList<AffixSlotData>> ReadAffixesAsync(CancellationToken cancellationToken)
        => Task.FromResult<IReadOnlyList<AffixSlotData>>(Array.Empty<AffixSlotData>());
    public Task WriteAffixesAsync(IReadOnlyList<AffixSlotData> slots, CancellationToken cancellationToken)
        => Task.CompletedTask;

    public Task<EquipmentData> ReadEquipmentAsync(CancellationToken cancellationToken)
    {
        ReadEquipmentCount++;
        return Task.FromResult(equipment);
    }

    public Task WriteEquipmentAsync(EquipmentData data, CancellationToken cancellationToken)
    {
        WriteEquipmentCount++;
        equipment = data;
        return Task.CompletedTask;
    }

    public Task<SoulCoreData> ReadSoulCoreAsync(CancellationToken cancellationToken)
        => Task.FromResult(new SoulCoreData(0, 0));

    public Task WriteSoulCoreAsync(SoulCoreData data, CancellationToken cancellationToken)
        => Task.CompletedTask;

    public Task<ScrollData> ReadScrollAsync(CancellationToken cancellationToken)
        => Task.FromResult(new ScrollData(0, 0));

    public Task WriteScrollAsync(ScrollData data, CancellationToken cancellationToken)
        => Task.CompletedTask;

}

sealed class StaticResponseHandler(string html) : HttpMessageHandler
{
    protected override Task<HttpResponseMessage> SendAsync(
        HttpRequestMessage request,
        CancellationToken cancellationToken)
    {
        var response = new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StringContent(html, Encoding.UTF8, "text/html"),
            RequestMessage = request,
        };
        return Task.FromResult(response);
    }
}

sealed class FailingResponseHandler : HttpMessageHandler
{
    protected override Task<HttpResponseMessage> SendAsync(
        HttpRequestMessage request,
        CancellationToken cancellationToken)
        => Task.FromException<HttpResponseMessage>(new HttpRequestException("Simulated network failure"));
}

sealed class CanceledResponseHandler : HttpMessageHandler
{
    protected override Task<HttpResponseMessage> SendAsync(
        HttpRequestMessage request,
        CancellationToken cancellationToken)
        => Task.FromCanceled<HttpResponseMessage>(cancellationToken);
}
