#pragma once

#include <windows.h>
#include <cstdint>

typedef uint64_t QWORD;

#ifdef NIOH3AFFIXCORE_EXPORTS
#define NIOH3AFFIXCORE_API __declspec(dllexport)
#else
#define NIOH3AFFIXCORE_API __declspec(dllimport)
#endif

// 装备类型枚举
enum EquipmentType {
    EQUIP_TYPE_UNKNOWN = 0,
    EQUIP_TYPE_WEAPON = 1,
    EQUIP_TYPE_ARMOR = 2,
    EQUIP_TYPE_SOUL_CORE = 3,
    EQUIP_TYPE_SCROLL = 4
};

extern "C" {
    // 进程管理
    NIOH3AFFIXCORE_API bool __cdecl AttachProcess(DWORD processId);
    NIOH3AFFIXCORE_API void __cdecl DetachProcess();
    NIOH3AFFIXCORE_API bool __cdecl IsAttached();

    // Hook 管理
    NIOH3AFFIXCORE_API bool __cdecl EnableCapture();
    NIOH3AFFIXCORE_API void __cdecl DisableCapture();
    NIOH3AFFIXCORE_API bool __cdecl IsCaptureEnabled();

    // 装备类型查询
    NIOH3AFFIXCORE_API int __cdecl GetCurrentEquipmentType();
    // 非绘卷目标由 UI 手动指定：1=武器，3=魂核。
    NIOH3AFFIXCORE_API bool __cdecl SetNonScrollEquipmentType(int equipmentType);
    NIOH3AFFIXCORE_API bool __cdecl IsWeaponMode();

    // 装备基址
    NIOH3AFFIXCORE_API QWORD __cdecl GetEquipmentBase();

    // 调试函数 - 分别获取武器和装备的Hook状态和基址
    NIOH3AFFIXCORE_API bool __cdecl IsWeaponHookEnabled();
    NIOH3AFFIXCORE_API bool __cdecl IsArmorHookEnabled();
    NIOH3AFFIXCORE_API bool __cdecl IsSoulCoreHookEnabled();
    NIOH3AFFIXCORE_API QWORD __cdecl GetWeaponBase();
    NIOH3AFFIXCORE_API QWORD __cdecl GetArmorBase();
    NIOH3AFFIXCORE_API QWORD __cdecl GetSoulCoreBase();

    // 词条读写
    NIOH3AFFIXCORE_API bool __cdecl ReadAffix(int slotIndex, int* outId, int* outLevel);
    NIOH3AFFIXCORE_API bool __cdecl WriteAffix(int slotIndex, int id, int level);

    // Extended affix read/write (includes 4 single-byte prefix fields).
    NIOH3AFFIXCORE_API bool __cdecl ReadAffixEx(
        int slotIndex,
        int* outId,
        int* outLevel,
        uint8_t* outPrefix1,
        uint8_t* outPrefix2,
        uint8_t* outPrefix3,
        uint8_t* outPrefix4
    );

    // Field mask bits for WriteAffixExMasked:
    // bit0: id, bit1: level, bit2..bit5: prefix1..prefix4
    NIOH3AFFIXCORE_API bool __cdecl WriteAffixExMasked(
        int slotIndex,
        int id,
        int level,
        uint8_t prefix1,
        uint8_t prefix2,
        uint8_t prefix3,
        uint8_t prefix4,
        uint32_t fieldMask
    );

    // 装备基础属性读写
    NIOH3AFFIXCORE_API bool __cdecl ReadEquipmentBasics(
        short* outItemId,
        short* outTransmogId,
        short* outLevel,
        int* outUnderworldSkillId,
        int* outFamiliarity,
        bool* outIsUnderworld
    );

    NIOH3AFFIXCORE_API bool __cdecl ReadEquipmentBasicsEx(
        short* outItemId,
        short* outTransmogId,
        short* outLevel,
        uint8_t* outEquipPlusValue,
        int* outQuality,
        int* outUnderworldSkillId,
        int* outFamiliarity,
        bool* outIsUnderworld
    );

    NIOH3AFFIXCORE_API bool __cdecl WriteEquipmentBasics(
        short itemId,
        short transmogId,
        short level,
        int underworldSkillId,
        int familiarity,
        bool isUnderworld
    );

    NIOH3AFFIXCORE_API bool __cdecl WriteEquipmentBasicsEx(
        short itemId,
        short transmogId,
        short level,
        uint8_t equipPlusValue,
        int quality,
        int underworldSkillId,
        int familiarity,
        bool isUnderworld
    );

    // 魂核已检查字段：+值和品质。
    NIOH3AFFIXCORE_API bool __cdecl ReadSoulCoreBasics(
        uint8_t* outEquipPlusValue,
        int* outQuality
    );
    NIOH3AFFIXCORE_API bool __cdecl WriteSoulCoreBasics(
        uint8_t equipPlusValue,
        int quality
    );

    NIOH3AFFIXCORE_API bool __cdecl ReadScrollBasics(uint8_t* outQuality, uint8_t* outChallengeCount);
    NIOH3AFFIXCORE_API bool __cdecl WriteScrollBasics(uint8_t quality, uint8_t challengeCount);
    NIOH3AFFIXCORE_API bool __cdecl ReadScrollRules(
        uint16_t* outPresetId,
        uint16_t* outPresetCopyId,
        uint32_t* outParameterCode,
        uint32_t* outFlags,
        uint32_t* outMissionVariant,
        uint32_t* outTerrainCode);
    NIOH3AFFIXCORE_API bool __cdecl WriteScrollRules(
        uint16_t presetId,
        uint16_t presetCopyId,
        uint32_t parameterCode,
        uint32_t flags,
        uint32_t missionVariant,
        uint32_t terrainCode);

    // 获取最后一次错误信息
    NIOH3AFFIXCORE_API const char* __cdecl GetLastErrorMessage();

    // 技能学习条件绕过
    NIOH3AFFIXCORE_API bool __cdecl EnableSkillBypass();
    NIOH3AFFIXCORE_API bool __cdecl DisableSkillBypass();
    NIOH3AFFIXCORE_API bool __cdecl IsSkillBypassEnabled();
}
