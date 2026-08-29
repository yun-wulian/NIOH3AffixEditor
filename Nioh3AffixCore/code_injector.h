#pragma once

#include <windows.h>
#include <cstdint>

typedef uint64_t QWORD;

// Hook类型枚举
enum class HookType {
    Weapon,   // 捕获 r14，覆盖 6 字节
    Armor,    // 捕获 rbx，覆盖 8 字节
    SoulCore  // 捕获 r8，覆盖 7 字节
};

// 代码注入器类
class CodeInjector {
public:
    CodeInjector();
    ~CodeInjector();

    // 初始化注入器
    // process: 目标进程句柄
    // injectionPoint: 注入点地址 (AOB 扫描结果)
    // hookType: Hook类型 (武器或装备)
    bool Initialize(HANDLE process, QWORD injectionPoint, HookType hookType = HookType::Weapon);

    // 启用 hook
    bool Enable();

    // 禁用 hook (恢复原始代码)
    bool Disable();

    // 获取捕获的装备基址
    QWORD GetEquipmentBase() const;

    // 获取 Hook 实际命中的次数。即使游戏复用同一记录地址，计数也会递增。
    QWORD GetCaptureCounter() const;

    // 是否已启用
    bool IsEnabled() const { return m_enabled; }

    // 获取Hook类型
    HookType GetHookType() const { return m_hookType; }

private:
    HANDLE m_process;
    QWORD m_injectionPoint;
    QWORD m_allocatedMemory;
    QWORD m_equipmentVarAddr;
    QWORD m_captureCounterAddr;
    bool m_enabled;
    HookType m_hookType;

    // 原始代码备份 (最多16字节，支持8字节指令)
    BYTE m_originalBytes[16];
    int m_originalBytesCount;

    // 清理资源
    void Cleanup();

    // 生成武器Hook代码
    int GenerateWeaponHookCode(BYTE* buffer, QWORD returnAddr);

    // 生成装备Hook代码
    int GenerateArmorHookCode(BYTE* buffer, QWORD returnAddr);

    // 生成魂核Hook代码
    int GenerateSoulCoreHookCode(BYTE* buffer, QWORD returnAddr);
};
