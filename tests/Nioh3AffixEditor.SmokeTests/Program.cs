using Nioh3AffixEditor.Models;
using Nioh3AffixEditor.Engine;
using Nioh3AffixEditor.Services;
using Nioh3AffixEditor.ViewModels;
using System.Reflection;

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

var updateService = new UpdateCheckService(
    new HttpClient(),
    new UpdateCacheStore(Path.Combine(Path.GetTempPath(), "Nioh3AffixEditor-SmokeTests", "update_cache.json")));
var disabledRemoteResult = await updateService.CheckAsync(CancellationToken.None);
Require(disabledRemoteResult.LocalVersion == new Version(1, 1, 0, 0), $"Update service read the wrong local version: {disabledRemoteResult.LocalVersion}");
Require(disabledRemoteResult.RemoteVersion is null && !disabledRemoteResult.HasUpdate, "Disabled remote check unexpectedly reported an update");
Require(new UpdateCheckResult
{
    LocalVersion = new Version(1, 1, 0, 0),
    RemoteVersion = new Version(1, 1, 0, 0),
    PostUri = new Uri("about:blank"),
}.HasUpdate is false, "Same version was incorrectly reported as an update");
Require(new UpdateCheckResult
{
    LocalVersion = new Version(1, 1, 0, 0),
    RemoteVersion = new Version(1, 1, 1, 0),
    PostUri = new Uri("about:blank"),
}.HasUpdate, "Newer remote version was not recognized");

Console.WriteLine($"PASS version={applicationVersion} embeddedNameTables={embeddedNameTableCount} resourceFreeOptions=0 filteredRefreshes={filteredCollectionNotifications} remoteCheck=disabled comparison=pass");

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
}
