#include "exports.h"
#include "aob_scanner.h"
#include "code_injector.h"
#include "memory_layout.h"
#include "skill_bypass_injector.h"
#include <mutex>
#include <string>

// 全局状态
static HANDLE g_processHandle = nullptr;
static CodeInjector g_weaponInjector;   // 武器Hook
static CodeInjector g_armorInjector;    // 装备Hook
static CodeInjector g_soulCoreInjector; // 魂核Hook
static SkillBypassInjector g_skillBypassInjector; // 技能学习条件绕过
static std::recursive_mutex g_mutex;
static std::string g_lastError;

// 时间戳和基址缓存，用于自动切换
static QWORD g_weaponTimestamp = 0;
static QWORD g_armorTimestamp = 0;
static QWORD g_soulCoreTimestamp = 0;
static QWORD g_lastWeaponBase = 0;
static QWORD g_lastArmorBase = 0;
static QWORD g_lastSoulCoreBase = 0;
static QWORD g_lastWeaponCaptureCounter = 0;
static QWORD g_lastArmorCaptureCounter = 0;
static QWORD g_lastSoulCoreCaptureCounter = 0;
// 武器与魂核的记录格式尚不能稳定自动区分；默认武器，并由 UI 选择魂核。
static EquipmentType g_nonScrollEquipmentType = EQUIP_TYPE_WEAPON;

static void SetLastError(const char* msg) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    g_lastError = msg;
}

static void UpdateCaptureTimestamps() {
    QWORD weaponBase = g_weaponInjector.GetEquipmentBase();
    QWORD armorBase = g_armorInjector.GetEquipmentBase();
    QWORD soulCoreBase = g_soulCoreInjector.GetEquipmentBase();
    QWORD weaponCaptureCounter = g_weaponInjector.GetCaptureCounter();
    QWORD armorCaptureCounter = g_armorInjector.GetCaptureCounter();
    QWORD soulCoreCaptureCounter = g_soulCoreInjector.GetCaptureCounter();
    QWORD now = GetTickCount64();

    if ((weaponBase != g_lastWeaponBase || weaponCaptureCounter != g_lastWeaponCaptureCounter)
        && weaponBase != 0) {
        g_lastWeaponBase = weaponBase;
        g_lastWeaponCaptureCounter = weaponCaptureCounter;
        g_weaponTimestamp = now;
    }
    if ((armorBase != g_lastArmorBase || armorCaptureCounter != g_lastArmorCaptureCounter)
        && armorBase != 0) {
        g_lastArmorBase = armorBase;
        g_lastArmorCaptureCounter = armorCaptureCounter;
        g_armorTimestamp = now;
    }
    if ((soulCoreBase != g_lastSoulCoreBase || soulCoreCaptureCounter != g_lastSoulCoreCaptureCounter)
        && soulCoreBase != 0) {
        g_lastSoulCoreBase = soulCoreBase;
        g_lastSoulCoreCaptureCounter = soulCoreCaptureCounter;
        g_soulCoreTimestamp = now;
    }
}

// 返回最近捕获到的记录基址。
static QWORD GetActiveEquipmentBase() {
    UpdateCaptureTimestamps();

    QWORD weaponBase = g_weaponInjector.GetEquipmentBase();
    QWORD armorBase = g_armorInjector.GetEquipmentBase();
    QWORD soulCoreBase = g_soulCoreInjector.GetEquipmentBase();

    if (g_soulCoreTimestamp > g_armorTimestamp && g_soulCoreTimestamp > g_weaponTimestamp && soulCoreBase != 0) {
        return soulCoreBase;
    }
    if (g_armorTimestamp > g_weaponTimestamp && armorBase != 0) {
        return armorBase;
    }
    if (weaponBase != 0) {
        return weaponBase;
    }
    if (armorBase != 0) {
        return armorBase;
    }
    return soulCoreBase;
}

static EquipmentType GetCurrentType() {
    UpdateCaptureTimestamps();

    QWORD soulCoreBase = g_soulCoreInjector.GetEquipmentBase();
    QWORD weaponBase = g_weaponInjector.GetEquipmentBase();
    QWORD armorBase = g_armorInjector.GetEquipmentBase();

    if (soulCoreBase != 0) {
        BYTE recordType = 0;
        SIZE_T bytesRead = 0;
        if (ReadProcessMemory(
            g_processHandle,
            (LPCVOID)(soulCoreBase + EquipmentLayout::RECORD_TYPE_OFFSET),
            &recordType,
            sizeof(recordType),
            &bytesRead
        ) && bytesRead == sizeof(recordType)) {
            if (recordType == EquipmentLayout::SCROLL_RECORD_TYPE) {
                return EQUIP_TYPE_SCROLL;
            }

        }
    }

    // Only scroll has a verified automatic discriminator.  Weapon/soul-core
    // presentation and read/write behavior are selected explicitly by the UI.
    return g_nonScrollEquipmentType;
}

extern "C" {

NIOH3AFFIXCORE_API bool __cdecl AttachProcess(DWORD processId) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (g_processHandle != nullptr) {
        SetLastError("Already attached to a process");
        return false;
    }

    g_processHandle = OpenProcess(
        PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_VM_OPERATION | PROCESS_QUERY_INFORMATION,
        FALSE,
        processId
    );

    if (g_processHandle == nullptr) {
        SetLastError("Failed to open process");
        return false;
    }

    // 重置时间戳和缓存
    g_weaponTimestamp = 0;
    g_armorTimestamp = 0;
    g_soulCoreTimestamp = 0;
    g_lastWeaponBase = 0;
    g_lastArmorBase = 0;
    g_lastSoulCoreBase = 0;
    g_lastWeaponCaptureCounter = 0;
    g_lastArmorCaptureCounter = 0;
    g_lastSoulCoreCaptureCounter = 0;
    g_nonScrollEquipmentType = EQUIP_TYPE_WEAPON;

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API void __cdecl DetachProcess() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (g_weaponInjector.IsEnabled()) {
        g_weaponInjector.Disable();
    }
    if (g_armorInjector.IsEnabled()) {
        g_armorInjector.Disable();
    }
    if (g_soulCoreInjector.IsEnabled()) {
        g_soulCoreInjector.Disable();
    }
    if (g_skillBypassInjector.IsEnabled()) {
        g_skillBypassInjector.Disable();
    }
    g_skillBypassInjector.Cleanup();

    if (g_processHandle != nullptr) {
        CloseHandle(g_processHandle);
        g_processHandle = nullptr;
    }

    // 重置时间戳和缓存
    g_weaponTimestamp = 0;
    g_armorTimestamp = 0;
    g_soulCoreTimestamp = 0;
    g_lastWeaponBase = 0;
    g_lastArmorBase = 0;
    g_lastSoulCoreBase = 0;
    g_lastWeaponCaptureCounter = 0;
    g_lastArmorCaptureCounter = 0;
    g_lastSoulCoreCaptureCounter = 0;
    g_nonScrollEquipmentType = EQUIP_TYPE_WEAPON;

    g_lastError.clear();
}

NIOH3AFFIXCORE_API bool __cdecl IsAttached() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    return g_processHandle != nullptr;
}

NIOH3AFFIXCORE_API bool __cdecl EnableCapture() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (g_processHandle == nullptr) {
        SetLastError("Not attached to any process");
        return false;
    }

    bool weaponEnabled = g_weaponInjector.IsEnabled();
    bool armorEnabled = g_armorInjector.IsEnabled();
    bool soulCoreEnabled = g_soulCoreInjector.IsEnabled();

    if (weaponEnabled && armorEnabled && soulCoreEnabled) {
        return true;
    }

    // 启用武器Hook
    if (!weaponEnabled) {
        QWORD weaponInjectionPoint = AobScan(g_processHandle, AobPatterns::WEAPON_CAPTURE_AOB);
        if (weaponInjectionPoint == 0) {
            SetLastError("Weapon AOB pattern not found. Game version may be incompatible.");
            return false;
        }

        if (!g_weaponInjector.Initialize(g_processHandle, weaponInjectionPoint, HookType::Weapon)) {
            SetLastError("Failed to initialize weapon code injector");
            return false;
        }

        if (!g_weaponInjector.Enable()) {
            SetLastError("Failed to enable weapon hook");
            return false;
        }
    }

    // 启用装备Hook。失败不影响武器或魂核词条编辑。
    if (!armorEnabled) {
        QWORD armorInjectionPoint = AobScan(g_processHandle, AobPatterns::ARMOR_CAPTURE_AOB);
        if (armorInjectionPoint != 0
            && g_armorInjector.Initialize(g_processHandle, armorInjectionPoint, HookType::Armor)) {
            g_armorInjector.Enable();
        }
    }

    // AOB 匹配从目标指令前 12 字节开始，目标是 mov [rdi+1B0],r8。
    if (!soulCoreEnabled) {
        QWORD soulCorePatternStart = AobScan(g_processHandle, AobPatterns::SOUL_CORE_CAPTURE_AOB);
        QWORD soulCoreInjectionPoint = soulCorePatternStart == 0 ? 0 : soulCorePatternStart + 12;
        if (soulCoreInjectionPoint != 0
            && g_soulCoreInjector.Initialize(g_processHandle, soulCoreInjectionPoint, HookType::SoulCore)) {
            g_soulCoreInjector.Enable();
        }
    }

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API void __cdecl DisableCapture() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (g_weaponInjector.IsEnabled()) {
        g_weaponInjector.Disable();
    }
    if (g_armorInjector.IsEnabled()) {
        g_armorInjector.Disable();
    }
    if (g_soulCoreInjector.IsEnabled()) {
        g_soulCoreInjector.Disable();
    }
}

NIOH3AFFIXCORE_API bool __cdecl IsCaptureEnabled() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    // 只要武器Hook启用就算启用
    return g_weaponInjector.IsEnabled();
}

NIOH3AFFIXCORE_API int __cdecl GetCurrentEquipmentType() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    return (int)GetCurrentType();
}

NIOH3AFFIXCORE_API bool __cdecl IsWeaponMode() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    EquipmentType type = GetCurrentType();
    return type == EQUIP_TYPE_WEAPON || type == EQUIP_TYPE_UNKNOWN;
}

NIOH3AFFIXCORE_API QWORD __cdecl GetEquipmentBase() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    return GetActiveEquipmentBase();
}

NIOH3AFFIXCORE_API bool __cdecl IsWeaponHookEnabled() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    return g_weaponInjector.IsEnabled();
}

NIOH3AFFIXCORE_API bool __cdecl IsArmorHookEnabled() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    return g_armorInjector.IsEnabled();
}

NIOH3AFFIXCORE_API QWORD __cdecl GetWeaponBase() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    return g_weaponInjector.GetEquipmentBase();
}

NIOH3AFFIXCORE_API QWORD __cdecl GetArmorBase() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    return g_armorInjector.GetEquipmentBase();
}

NIOH3AFFIXCORE_API bool __cdecl IsSoulCoreHookEnabled() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    return g_soulCoreInjector.IsEnabled();
}

NIOH3AFFIXCORE_API QWORD __cdecl GetSoulCoreBase() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    return g_soulCoreInjector.GetEquipmentBase();
}

NIOH3AFFIXCORE_API bool __cdecl ReadAffix(int slotIndex, int* outId, int* outLevel) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (g_processHandle == nullptr) {
        SetLastError("Not attached to any process");
        return false;
    }

    if (slotIndex < 0 || slotIndex >= MemoryLayout::AFFIX_SLOT_COUNT) {
        SetLastError("Invalid slot index");
        return false;
    }

    QWORD equipBase = GetActiveEquipmentBase();
    if (equipBase == 0) {
        SetLastError("Equipment base address not captured yet");
        return false;
    }

    // 读取词条 ID
    int idOffset = MemoryLayout::GetAffixIdOffset(slotIndex);
    QWORD idAddr = equipBase + idOffset;
    SIZE_T bytesRead;
    int id = 0;
    if (!ReadProcessMemory(g_processHandle, (LPCVOID)idAddr, &id, sizeof(id), &bytesRead)) {
        SetLastError("Failed to read affix ID");
        return false;
    }

    // 读取词条等级
    int levelOffset = MemoryLayout::GetAffixLevelOffset(slotIndex);
    QWORD levelAddr = equipBase + levelOffset;
    int level = 0;
    if (!ReadProcessMemory(g_processHandle, (LPCVOID)levelAddr, &level, sizeof(level), &bytesRead)) {
        SetLastError("Failed to read affix level");
        return false;
    }

    if (outId) *outId = id;
    if (outLevel) *outLevel = level;

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl WriteAffix(int slotIndex, int id, int level) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (g_processHandle == nullptr) {
        SetLastError("Not attached to any process");
        return false;
    }

    if (slotIndex < 0 || slotIndex >= MemoryLayout::AFFIX_SLOT_COUNT) {
        SetLastError("Invalid slot index");
        return false;
    }

    QWORD equipBase = GetActiveEquipmentBase();
    if (equipBase == 0) {
        SetLastError("Equipment base address not captured yet");
        return false;
    }

    // 写入词条 ID
    int idOffset = MemoryLayout::GetAffixIdOffset(slotIndex);
    QWORD idAddr = equipBase + idOffset;
    SIZE_T bytesWritten;
    if (!WriteProcessMemory(g_processHandle, (LPVOID)idAddr, &id, sizeof(id), &bytesWritten)) {
        SetLastError("Failed to write affix ID");
        return false;
    }

    // 写入词条等级
    int levelOffset = MemoryLayout::GetAffixLevelOffset(slotIndex);
    QWORD levelAddr = equipBase + levelOffset;
    if (!WriteProcessMemory(g_processHandle, (LPVOID)levelAddr, &level, sizeof(level), &bytesWritten)) {
        SetLastError("Failed to write affix level");
        return false;
    }

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl ReadAffixEx(
    int slotIndex,
    int* outId,
    int* outLevel,
    uint8_t* outPrefix1,
    uint8_t* outPrefix2,
    uint8_t* outPrefix3,
    uint8_t* outPrefix4
) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (g_processHandle == nullptr) {
        SetLastError("Not attached to any process");
        return false;
    }

    if (slotIndex < 0 || slotIndex >= MemoryLayout::AFFIX_SLOT_COUNT) {
        SetLastError("Invalid slot index");
        return false;
    }

    QWORD equipBase = GetActiveEquipmentBase();
    if (equipBase == 0) {
        SetLastError("Equipment base address not captured yet");
        return false;
    }

    SIZE_T bytesRead;

    // Read affix ID
    int idOffset = MemoryLayout::GetAffixIdOffset(slotIndex);
    QWORD idAddr = equipBase + idOffset;
    int id = 0;
    if (!ReadProcessMemory(g_processHandle, (LPCVOID)idAddr, &id, sizeof(id), &bytesRead)) {
        SetLastError("Failed to read affix ID");
        return false;
    }

    // Read affix level
    int levelOffset = MemoryLayout::GetAffixLevelOffset(slotIndex);
    QWORD levelAddr = equipBase + levelOffset;
    int level = 0;
    if (!ReadProcessMemory(g_processHandle, (LPCVOID)levelAddr, &level, sizeof(level), &bytesRead)) {
        SetLastError("Failed to read affix level");
        return false;
    }

    // Read 4 prefix bytes (level offset + 4..+7)
    int prefixOffset = MemoryLayout::GetAffixPrefixOffset(slotIndex, 0);
    QWORD prefixAddr = equipBase + prefixOffset;
    uint8_t prefixes[4] = { 0, 0, 0, 0 };
    if (!ReadProcessMemory(g_processHandle, (LPCVOID)prefixAddr, prefixes, sizeof(prefixes), &bytesRead)) {
        SetLastError("Failed to read affix prefixes");
        return false;
    }

    if (outId) *outId = id;
    if (outLevel) *outLevel = level;
    if (outPrefix1) *outPrefix1 = prefixes[0];
    if (outPrefix2) *outPrefix2 = prefixes[1];
    if (outPrefix3) *outPrefix3 = prefixes[2];
    if (outPrefix4) *outPrefix4 = prefixes[3];

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl WriteAffixExMasked(
    int slotIndex,
    int id,
    int level,
    uint8_t prefix1,
    uint8_t prefix2,
    uint8_t prefix3,
    uint8_t prefix4,
    uint32_t fieldMask
) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (g_processHandle == nullptr) {
        SetLastError("Not attached to any process");
        return false;
    }

    if (slotIndex < 0 || slotIndex >= MemoryLayout::AFFIX_SLOT_COUNT) {
        SetLastError("Invalid slot index");
        return false;
    }

    if (fieldMask == 0) {
        g_lastError.clear();
        return true;
    }

    QWORD equipBase = GetActiveEquipmentBase();
    if (equipBase == 0) {
        SetLastError("Equipment base address not captured yet");
        return false;
    }

    SIZE_T bytesWritten;

    // bit0: id
    if ((fieldMask & (1u << 0)) != 0) {
        int idOffset = MemoryLayout::GetAffixIdOffset(slotIndex);
        QWORD idAddr = equipBase + idOffset;
        if (!WriteProcessMemory(g_processHandle, (LPVOID)idAddr, &id, sizeof(id), &bytesWritten)) {
            SetLastError("Failed to write affix ID");
            return false;
        }
    }

    // bit1: level
    if ((fieldMask & (1u << 1)) != 0) {
        int levelOffset = MemoryLayout::GetAffixLevelOffset(slotIndex);
        QWORD levelAddr = equipBase + levelOffset;
        if (!WriteProcessMemory(g_processHandle, (LPVOID)levelAddr, &level, sizeof(level), &bytesWritten)) {
            SetLastError("Failed to write affix level");
            return false;
        }
    }

    // bit2..bit5: prefix1..prefix4
    if ((fieldMask & ((1u << 2) | (1u << 3) | (1u << 4) | (1u << 5))) != 0) {
        int prefixOffset = MemoryLayout::GetAffixPrefixOffset(slotIndex, 0);
        QWORD prefixAddr = equipBase + prefixOffset;

        if ((fieldMask & (1u << 2)) != 0) {
            if (!WriteProcessMemory(g_processHandle, (LPVOID)(prefixAddr + 0), &prefix1, sizeof(prefix1), &bytesWritten)) {
                SetLastError("Failed to write affix prefix1");
                return false;
            }
        }
        if ((fieldMask & (1u << 3)) != 0) {
            if (!WriteProcessMemory(g_processHandle, (LPVOID)(prefixAddr + 1), &prefix2, sizeof(prefix2), &bytesWritten)) {
                SetLastError("Failed to write affix prefix2");
                return false;
            }
        }
        if ((fieldMask & (1u << 4)) != 0) {
            if (!WriteProcessMemory(g_processHandle, (LPVOID)(prefixAddr + 2), &prefix3, sizeof(prefix3), &bytesWritten)) {
                SetLastError("Failed to write affix prefix3");
                return false;
            }
        }
        if ((fieldMask & (1u << 5)) != 0) {
            if (!WriteProcessMemory(g_processHandle, (LPVOID)(prefixAddr + 3), &prefix4, sizeof(prefix4), &bytesWritten)) {
                SetLastError("Failed to write affix prefix4");
                return false;
            }
        }
    }

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API const char* __cdecl GetLastErrorMessage() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    return g_lastError.c_str();
}

NIOH3AFFIXCORE_API bool __cdecl ReadEquipmentBasics(
    short* outItemId,
    short* outTransmogId,
    short* outLevel,
    int* outUnderworldSkillId,
    int* outFamiliarity,
    bool* outIsUnderworld
) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (g_processHandle == nullptr) {
        SetLastError("Not attached to any process");
        return false;
    }

    QWORD equipBase = GetActiveEquipmentBase();
    if (equipBase == 0) {
        SetLastError("Equipment base address not captured yet");
        return false;
    }

    SIZE_T bytesRead;
    bool isWeapon = IsWeaponMode();

    // 读取物品ID (2 bytes)
    if (outItemId) {
        short itemId = 0;
        QWORD addr = equipBase + EquipmentLayout::ITEM_ID_OFFSET;
        if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &itemId, sizeof(itemId), &bytesRead)) {
            SetLastError("Failed to read item ID");
            return false;
        }
        *outItemId = itemId;
    }

    // 读取幻化ID (2 bytes)
    if (outTransmogId) {
        short transmogId = 0;
        QWORD addr = equipBase + EquipmentLayout::TRANSMOG_ID_OFFSET;
        if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &transmogId, sizeof(transmogId), &bytesRead)) {
            SetLastError("Failed to read transmog ID");
            return false;
        }
        *outTransmogId = transmogId;
    }

    // 读取等级 (2 bytes)
    if (outLevel) {
        short level = 0;
        QWORD addr = equipBase + EquipmentLayout::LEVEL_OFFSET;
        if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &level, sizeof(level), &bytesRead)) {
            SetLastError("Failed to read level");
            return false;
        }
        *outLevel = level;
    }

    // 以下字段只有武器才有
    if (isWeapon) {
        // 读取地狱技能ID (4 bytes)
        if (outUnderworldSkillId) {
            int skillId = 0;
            QWORD addr = equipBase + EquipmentLayout::UNDERWORLD_SKILL_ID_OFFSET;
            if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &skillId, sizeof(skillId), &bytesRead)) {
                SetLastError("Failed to read underworld skill ID");
                return false;
            }
            *outUnderworldSkillId = skillId;
        }

        // 读取爱用度 (4 bytes)
        if (outFamiliarity) {
            int familiarity = 0;
            QWORD addr = equipBase + EquipmentLayout::FAMILIARITY_OFFSET;
            if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &familiarity, sizeof(familiarity), &bytesRead)) {
                SetLastError("Failed to read familiarity");
                return false;
            }
            *outFamiliarity = familiarity;
        }

        // 读取是否是地狱武器 (1 bit)
        if (outIsUnderworld) {
            BYTE flagByte = 0;
            QWORD addr = equipBase + EquipmentLayout::UNDERWORLD_FLAG_OFFSET;
            if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &flagByte, sizeof(flagByte), &bytesRead)) {
                SetLastError("Failed to read underworld flag");
                return false;
            }
            *outIsUnderworld = (flagByte & (1 << EquipmentLayout::UNDERWORLD_FLAG_BIT)) != 0;
        }
    } else {
        // 装备模式下，武器独有字段返回默认值
        if (outUnderworldSkillId) *outUnderworldSkillId = 0;
        if (outFamiliarity) *outFamiliarity = 0;
        if (outIsUnderworld) *outIsUnderworld = false;
    }

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl ReadEquipmentBasicsEx(
    short* outItemId,
    short* outTransmogId,
    short* outLevel,
    uint8_t* outEquipPlusValue,
    int* outQuality,
    int* outUnderworldSkillId,
    int* outFamiliarity,
    bool* outIsUnderworld
) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (g_processHandle == nullptr) {
        SetLastError("Not attached to any process");
        return false;
    }

    QWORD equipBase = GetActiveEquipmentBase();
    if (equipBase == 0) {
        SetLastError("Equipment base address not captured yet");
        return false;
    }

    SIZE_T bytesRead;
    bool isWeapon = IsWeaponMode();

    // 读取物品ID (2 bytes)
    if (outItemId) {
        short itemId = 0;
        QWORD addr = equipBase + EquipmentLayout::ITEM_ID_OFFSET;
        if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &itemId, sizeof(itemId), &bytesRead)) {
            SetLastError("Failed to read item ID");
            return false;
        }
        *outItemId = itemId;
    }

    // 读取幻化ID (2 bytes)
    if (outTransmogId) {
        short transmogId = 0;
        QWORD addr = equipBase + EquipmentLayout::TRANSMOG_ID_OFFSET;
        if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &transmogId, sizeof(transmogId), &bytesRead)) {
            SetLastError("Failed to read transmog ID");
            return false;
        }
        *outTransmogId = transmogId;
    }

    // 读取等级 (2 bytes)
    if (outLevel) {
        short level = 0;
        QWORD addr = equipBase + EquipmentLayout::LEVEL_OFFSET;
        if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &level, sizeof(level), &bytesRead)) {
            SetLastError("Failed to read level");
            return false;
        }
        *outLevel = level;
    }

    if (outEquipPlusValue) {
        uint8_t equipPlusValue = 0;
        QWORD addr = equipBase + EquipmentLayout::EQUIPMENT_PLUS_VALUE_OFFSET;
        if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &equipPlusValue, sizeof(equipPlusValue), &bytesRead)) {
            SetLastError("Failed to read equip plus value");
            return false;
        }
        *outEquipPlusValue = equipPlusValue;
    }

    // 读取品质/稀有度 (4 bytes)
    if (outQuality) {
        int quality = 0;
        QWORD addr = equipBase + EquipmentLayout::QUALITY_OFFSET;
        if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &quality, sizeof(quality), &bytesRead)) {
            SetLastError("Failed to read quality");
            return false;
        }
        *outQuality = quality;
    }

    // 以下字段只有武器才有
    if (isWeapon) {
        // 读取地狱技能ID (4 bytes)
        if (outUnderworldSkillId) {
            int skillId = 0;
            QWORD addr = equipBase + EquipmentLayout::UNDERWORLD_SKILL_ID_OFFSET;
            if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &skillId, sizeof(skillId), &bytesRead)) {
                SetLastError("Failed to read underworld skill ID");
                return false;
            }
            *outUnderworldSkillId = skillId;
        }

        // 读取爱用度 (4 bytes)
        if (outFamiliarity) {
            int familiarity = 0;
            QWORD addr = equipBase + EquipmentLayout::FAMILIARITY_OFFSET;
            if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &familiarity, sizeof(familiarity), &bytesRead)) {
                SetLastError("Failed to read familiarity");
                return false;
            }
            *outFamiliarity = familiarity;
        }

        // 读取是否是地狱武器 (1 bit)
        if (outIsUnderworld) {
            BYTE flagByte = 0;
            QWORD addr = equipBase + EquipmentLayout::UNDERWORLD_FLAG_OFFSET;
            if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &flagByte, sizeof(flagByte), &bytesRead)) {
                SetLastError("Failed to read underworld flag");
                return false;
            }
            *outIsUnderworld = (flagByte & (1 << EquipmentLayout::UNDERWORLD_FLAG_BIT)) != 0;
        }
    } else {
        // 装备模式下，武器独有字段返回默认值
        if (outUnderworldSkillId) *outUnderworldSkillId = 0;
        if (outFamiliarity) *outFamiliarity = 0;
        if (outIsUnderworld) *outIsUnderworld = false;
    }

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl WriteEquipmentBasics(
    short itemId,
    short transmogId,
    short level,
    int underworldSkillId,
    int familiarity,
    bool isUnderworld
) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (g_processHandle == nullptr) {
        SetLastError("Not attached to any process");
        return false;
    }

    QWORD equipBase = GetActiveEquipmentBase();
    if (equipBase == 0) {
        SetLastError("Equipment base address not captured yet");
        return false;
    }

    SIZE_T bytesWritten;
    SIZE_T bytesRead;
    bool isWeapon = IsWeaponMode();

    // 写入物品ID (2 bytes)
    {
        QWORD addr = equipBase + EquipmentLayout::ITEM_ID_OFFSET;
        if (!WriteProcessMemory(g_processHandle, (LPVOID)addr, &itemId, sizeof(itemId), &bytesWritten)) {
            SetLastError("Failed to write item ID");
            return false;
        }
    }

    // 写入幻化ID (2 bytes)
    {
        QWORD addr = equipBase + EquipmentLayout::TRANSMOG_ID_OFFSET;
        if (!WriteProcessMemory(g_processHandle, (LPVOID)addr, &transmogId, sizeof(transmogId), &bytesWritten)) {
            SetLastError("Failed to write transmog ID");
            return false;
        }
    }

    // 写入等级 (2 bytes)
    {
        QWORD addr = equipBase + EquipmentLayout::LEVEL_OFFSET;
        if (!WriteProcessMemory(g_processHandle, (LPVOID)addr, &level, sizeof(level), &bytesWritten)) {
            SetLastError("Failed to write level");
            return false;
        }
    }

    // 以下字段只有武器才写入
    if (isWeapon) {
        // 写入地狱技能ID (4 bytes)
        {
            QWORD addr = equipBase + EquipmentLayout::UNDERWORLD_SKILL_ID_OFFSET;
            if (!WriteProcessMemory(g_processHandle, (LPVOID)addr, &underworldSkillId, sizeof(underworldSkillId), &bytesWritten)) {
                SetLastError("Failed to write underworld skill ID");
                return false;
            }
        }

        // 写入爱用度 (4 bytes)
        {
            QWORD addr = equipBase + EquipmentLayout::FAMILIARITY_OFFSET;
            if (!WriteProcessMemory(g_processHandle, (LPVOID)addr, &familiarity, sizeof(familiarity), &bytesWritten)) {
                SetLastError("Failed to write familiarity");
                return false;
            }
        }

        // 写入是否是地狱武器 (1 bit) - 需要读取-修改-写入
        {
            QWORD addr = equipBase + EquipmentLayout::UNDERWORLD_FLAG_OFFSET;
            BYTE flagByte = 0;
            if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &flagByte, sizeof(flagByte), &bytesRead)) {
                SetLastError("Failed to read underworld flag for modification");
                return false;
            }

            if (isUnderworld) {
                flagByte |= (1 << EquipmentLayout::UNDERWORLD_FLAG_BIT);
            } else {
                flagByte &= ~(1 << EquipmentLayout::UNDERWORLD_FLAG_BIT);
            }

            if (!WriteProcessMemory(g_processHandle, (LPVOID)addr, &flagByte, sizeof(flagByte), &bytesWritten)) {
                SetLastError("Failed to write underworld flag");
                return false;
            }
        }
    }

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl WriteEquipmentBasicsEx(
    short itemId,
    short transmogId,
    short level,
    uint8_t equipPlusValue,
    int quality,
    int underworldSkillId,
    int familiarity,
    bool isUnderworld
) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (g_processHandle == nullptr) {
        SetLastError("Not attached to any process");
        return false;
    }

    QWORD equipBase = GetActiveEquipmentBase();
    if (equipBase == 0) {
        SetLastError("Equipment base address not captured yet");
        return false;
    }

    SIZE_T bytesWritten;
    SIZE_T bytesRead;
    bool isWeapon = IsWeaponMode();

    // 写入物品ID (2 bytes)
    {
        QWORD addr = equipBase + EquipmentLayout::ITEM_ID_OFFSET;
        if (!WriteProcessMemory(g_processHandle, (LPVOID)addr, &itemId, sizeof(itemId), &bytesWritten)) {
            SetLastError("Failed to write item ID");
            return false;
        }
    }

    // 写入幻化ID (2 bytes)
    {
        QWORD addr = equipBase + EquipmentLayout::TRANSMOG_ID_OFFSET;
        if (!WriteProcessMemory(g_processHandle, (LPVOID)addr, &transmogId, sizeof(transmogId), &bytesWritten)) {
            SetLastError("Failed to write transmog ID");
            return false;
        }
    }

    // 写入等级 (2 bytes)
    {
        QWORD addr = equipBase + EquipmentLayout::LEVEL_OFFSET;
        if (!WriteProcessMemory(g_processHandle, (LPVOID)addr, &level, sizeof(level), &bytesWritten)) {
            SetLastError("Failed to write level");
            return false;
        }
    }

    {
        QWORD addr = equipBase + EquipmentLayout::EQUIPMENT_PLUS_VALUE_OFFSET;
        if (!WriteProcessMemory(g_processHandle, (LPVOID)addr, &equipPlusValue, sizeof(equipPlusValue), &bytesWritten)) {
            SetLastError("Failed to write equip plus value");
            return false;
        }
    }

    // 写入品质/稀有度 (4 bytes)
    {
        QWORD addr = equipBase + EquipmentLayout::QUALITY_OFFSET;
        if (!WriteProcessMemory(g_processHandle, (LPVOID)addr, &quality, sizeof(quality), &bytesWritten)) {
            SetLastError("Failed to write quality");
            return false;
        }
    }

    // 以下字段只有武器才写入
    if (isWeapon) {
        // 写入地狱技能ID (4 bytes)
        {
            QWORD addr = equipBase + EquipmentLayout::UNDERWORLD_SKILL_ID_OFFSET;
            if (!WriteProcessMemory(g_processHandle, (LPVOID)addr, &underworldSkillId, sizeof(underworldSkillId), &bytesWritten)) {
                SetLastError("Failed to write underworld skill ID");
                return false;
            }
        }

        // 写入爱用度 (4 bytes)
        {
            QWORD addr = equipBase + EquipmentLayout::FAMILIARITY_OFFSET;
            if (!WriteProcessMemory(g_processHandle, (LPVOID)addr, &familiarity, sizeof(familiarity), &bytesWritten)) {
                SetLastError("Failed to write familiarity");
                return false;
            }
        }

        // 写入是否是地狱武器 (1 bit) - 需要读-改-写
        {
            QWORD addr = equipBase + EquipmentLayout::UNDERWORLD_FLAG_OFFSET;
            BYTE flagByte = 0;
            if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, &flagByte, sizeof(flagByte), &bytesRead)) {
                SetLastError("Failed to read underworld flag for modification");
                return false;
            }

            if (isUnderworld) {
                flagByte |= (1 << EquipmentLayout::UNDERWORLD_FLAG_BIT);
            } else {
                flagByte &= ~(1 << EquipmentLayout::UNDERWORLD_FLAG_BIT);
            }

            if (!WriteProcessMemory(g_processHandle, (LPVOID)addr, &flagByte, sizeof(flagByte), &bytesWritten)) {
                SetLastError("Failed to write underworld flag");
                return false;
            }
        }
    }

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl ReadSoulCoreBasics(
    uint8_t* outEquipPlusValue,
    int* outQuality
) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (g_processHandle == nullptr) {
        SetLastError("Not attached to any process");
        return false;
    }
    if (GetCurrentType() != EQUIP_TYPE_SOUL_CORE) {
        SetLastError("Current record is not a soul core");
        return false;
    }

    QWORD soulCoreBase = g_soulCoreInjector.GetEquipmentBase();
    if (soulCoreBase == 0) {
        SetLastError("Soul core base address not captured yet");
        return false;
    }

    SIZE_T bytesRead;
    if (outEquipPlusValue) {
        QWORD addr = soulCoreBase + EquipmentLayout::EQUIPMENT_PLUS_VALUE_OFFSET;
        if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, outEquipPlusValue, sizeof(*outEquipPlusValue), &bytesRead)) {
            SetLastError("Failed to read soul core plus value");
            return false;
        }
    }
    if (outQuality) {
        QWORD addr = soulCoreBase + EquipmentLayout::QUALITY_OFFSET;
        if (!ReadProcessMemory(g_processHandle, (LPCVOID)addr, outQuality, sizeof(*outQuality), &bytesRead)) {
            SetLastError("Failed to read soul core quality");
            return false;
        }
    }

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl WriteSoulCoreBasics(
    uint8_t equipPlusValue,
    int quality
) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (g_processHandle == nullptr) {
        SetLastError("Not attached to any process");
        return false;
    }
    if (GetCurrentType() != EQUIP_TYPE_SOUL_CORE) {
        SetLastError("Current record is not a soul core");
        return false;
    }

    QWORD soulCoreBase = g_soulCoreInjector.GetEquipmentBase();
    if (soulCoreBase == 0) {
        SetLastError("Soul core base address not captured yet");
        return false;
    }

    SIZE_T bytesWritten;
    QWORD plusAddr = soulCoreBase + EquipmentLayout::EQUIPMENT_PLUS_VALUE_OFFSET;
    if (!WriteProcessMemory(g_processHandle, (LPVOID)plusAddr, &equipPlusValue, sizeof(equipPlusValue), &bytesWritten)) {
        SetLastError("Failed to write soul core plus value");
        return false;
    }

    QWORD qualityAddr = soulCoreBase + EquipmentLayout::QUALITY_OFFSET;
    if (!WriteProcessMemory(g_processHandle, (LPVOID)qualityAddr, &quality, sizeof(quality), &bytesWritten)) {
        SetLastError("Failed to write soul core quality");
        return false;
    }

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl ReadScrollBasics(uint8_t* outQuality, uint8_t* outChallengeCount) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    if (g_processHandle == nullptr) {
        SetLastError("Not attached to a process");
        return false;
    }
    if (GetCurrentType() != EQUIP_TYPE_SCROLL || (!outQuality && !outChallengeCount)) {
        SetLastError("Current record is not a scroll");
        return false;
    }
    QWORD base = g_soulCoreInjector.GetEquipmentBase();
    SIZE_T bytesRead;
    if (base == 0) {
        SetLastError("Scroll base address not captured yet");
        return false;
    }
    if (outQuality && (!ReadProcessMemory(g_processHandle, (LPCVOID)(base + EquipmentLayout::SCROLL_QUALITY_OFFSET), outQuality, 1, &bytesRead) || bytesRead != 1)) {
        SetLastError("Failed to read scroll quality");
        return false;
    }
    if (outChallengeCount && (!ReadProcessMemory(g_processHandle, (LPCVOID)(base + EquipmentLayout::SCROLL_CHALLENGE_COUNT_OFFSET), outChallengeCount, 1, &bytesRead) || bytesRead != 1)) {
        SetLastError("Failed to read scroll challenge count");
        return false;
    }
    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl WriteScrollBasics(uint8_t quality, uint8_t challengeCount) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    if (g_processHandle == nullptr) {
        SetLastError("Not attached to a process");
        return false;
    }
    if (GetCurrentType() != EQUIP_TYPE_SCROLL) {
        SetLastError("Current record is not a scroll");
        return false;
    }
    QWORD base = g_soulCoreInjector.GetEquipmentBase();
    SIZE_T bytesWritten;
    if (base == 0) {
        SetLastError("Scroll base address not captured yet");
        return false;
    }
    if (!WriteProcessMemory(g_processHandle, (LPVOID)(base + EquipmentLayout::SCROLL_QUALITY_OFFSET), &quality, 1, &bytesWritten) || bytesWritten != 1) {
        SetLastError("Failed to write scroll quality");
        return false;
    }
    if (!WriteProcessMemory(g_processHandle, (LPVOID)(base + EquipmentLayout::SCROLL_CHALLENGE_COUNT_OFFSET), &challengeCount, 1, &bytesWritten) || bytesWritten != 1) {
        SetLastError("Failed to write scroll challenge count");
        return false;
    }
    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl SetNonScrollEquipmentType(int equipmentType) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    if (equipmentType != EQUIP_TYPE_WEAPON && equipmentType != EQUIP_TYPE_SOUL_CORE) {
        SetLastError("Non-scroll equipment type must be weapon or soul core");
        return false;
    }

    g_nonScrollEquipmentType = static_cast<EquipmentType>(equipmentType);
    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl ReadScrollRules(
    uint16_t* outPresetId,
    uint16_t* outPresetCopyId,
    uint32_t* outParameterCode,
    uint32_t* outFlags,
    uint32_t* outMissionVariant,
    uint32_t* outTerrainCode
) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    if (g_processHandle == nullptr) {
        SetLastError("Not attached to a process");
        return false;
    }
    if (GetCurrentType() != EQUIP_TYPE_SCROLL
        || (!outPresetId && !outPresetCopyId && !outParameterCode && !outFlags
            && !outMissionVariant && !outTerrainCode)) {
        SetLastError("Current record is not a scroll");
        return false;
    }

    QWORD base = g_soulCoreInjector.GetEquipmentBase();
    if (base == 0) {
        SetLastError("Scroll base address not captured yet");
        return false;
    }

    SIZE_T bytesRead = 0;
    auto readField = [&](int offset, void* output, SIZE_T size, const char* error) -> bool {
        if (!output) return true;
        if (!ReadProcessMemory(g_processHandle, (LPCVOID)(base + offset), output, size, &bytesRead)
            || bytesRead != size) {
            SetLastError(error);
            return false;
        }
        return true;
    };

    if (!readField(EquipmentLayout::SCROLL_RULE_PRESET_ID_OFFSET, outPresetId, sizeof(uint16_t), "Failed to read scroll rule preset ID")
        || !readField(EquipmentLayout::SCROLL_RULE_PRESET_COPY_ID_OFFSET, outPresetCopyId, sizeof(uint16_t), "Failed to read scroll rule preset copy ID")
        || !readField(EquipmentLayout::SCROLL_RULE_PARAMETER_CODE_OFFSET, outParameterCode, sizeof(uint32_t), "Failed to read scroll rule parameter code")
        || !readField(EquipmentLayout::SCROLL_RULE_FLAGS_OFFSET, outFlags, sizeof(uint32_t), "Failed to read scroll rule flags")
        || !readField(EquipmentLayout::SCROLL_MISSION_VARIANT_OFFSET, outMissionVariant, sizeof(uint32_t), "Failed to read scroll mission variant")
        || !readField(EquipmentLayout::SCROLL_TERRAIN_CODE_OFFSET, outTerrainCode, sizeof(uint32_t), "Failed to read scroll terrain code")) {
        return false;
    }

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl WriteScrollRules(
    uint16_t presetId,
    uint16_t presetCopyId,
    uint32_t parameterCode,
    uint32_t flags,
    uint32_t missionVariant,
    uint32_t terrainCode
) {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    if (g_processHandle == nullptr) {
        SetLastError("Not attached to a process");
        return false;
    }
    if (GetCurrentType() != EQUIP_TYPE_SCROLL) {
        SetLastError("Current record is not a scroll");
        return false;
    }

    QWORD base = g_soulCoreInjector.GetEquipmentBase();
    if (base == 0) {
        SetLastError("Scroll base address not captured yet");
        return false;
    }

    SIZE_T bytesWritten = 0;
    auto writeField = [&](int offset, const void* input, SIZE_T size, const char* error) -> bool {
        if (!WriteProcessMemory(g_processHandle, (LPVOID)(base + offset), input, size, &bytesWritten)
            || bytesWritten != size) {
            SetLastError(error);
            return false;
        }
        return true;
    };

    if (!writeField(EquipmentLayout::SCROLL_RULE_PRESET_ID_OFFSET, &presetId, sizeof(presetId), "Failed to write scroll rule preset ID")
        || !writeField(EquipmentLayout::SCROLL_RULE_PRESET_COPY_ID_OFFSET, &presetCopyId, sizeof(presetCopyId), "Failed to write scroll rule preset copy ID")
        || !writeField(EquipmentLayout::SCROLL_RULE_PARAMETER_CODE_OFFSET, &parameterCode, sizeof(parameterCode), "Failed to write scroll rule parameter code")
        || !writeField(EquipmentLayout::SCROLL_RULE_FLAGS_OFFSET, &flags, sizeof(flags), "Failed to write scroll rule flags")
        || !writeField(EquipmentLayout::SCROLL_MISSION_VARIANT_OFFSET, &missionVariant, sizeof(missionVariant), "Failed to write scroll mission variant")
        || !writeField(EquipmentLayout::SCROLL_TERRAIN_CODE_OFFSET, &terrainCode, sizeof(terrainCode), "Failed to write scroll terrain code")) {
        return false;
    }

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl EnableSkillBypass() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (g_processHandle == nullptr) {
        SetLastError("Not attached to any process");
        return false;
    }

    // 如果已经启用，直接返回成功
    if (g_skillBypassInjector.IsEnabled()) {
        return true;
    }

    // 初始化（如果还没初始化）
    if (!g_skillBypassInjector.Initialize(g_processHandle)) {
        SetLastError("Failed to find skill bypass hook points. Game version may be incompatible.");
        return false;
    }

    if (!g_skillBypassInjector.Enable()) {
        SetLastError("Failed to enable skill bypass");
        return false;
    }

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl DisableSkillBypass() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);

    if (!g_skillBypassInjector.IsEnabled()) {
        return true;
    }

    if (!g_skillBypassInjector.Disable()) {
        SetLastError("Failed to disable skill bypass");
        return false;
    }

    g_lastError.clear();
    return true;
}

NIOH3AFFIXCORE_API bool __cdecl IsSkillBypassEnabled() {
    std::lock_guard<std::recursive_mutex> lock(g_mutex);
    return g_skillBypassInjector.IsEnabled();
}

} // extern "C"
