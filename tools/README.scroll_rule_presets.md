# 绘卷特殊规则／任务预设离线构建

预设的唯一键是绘卷头部的完整六字段，而不是单独的 `preset_id`：

```text
preset_id, preset_copy_id, parameter_code, flags, mission_variant, terrain_code
```

源清单位于 `data/scroll_rule_presets.json`。修改源清单后运行：

```powershell
uv run python tools/build_scroll_rule_presets.py
```

生成器输出：

- `Resources/scroll_rule_presets.csv`：修改器内置列表。
- `tools/generated/scroll_rule_presets.json`：带完整键、Rule ID、验证状态和来源的审计文件。

源清单中的可选 `selection_key` 对应 Entry 1116 记录的 `+0x28 u16`。游戏先把
`terrain_code` 解码成三个 `selection_key`，再用该键查找最终 Rule ID；它不是数值下限。

可以使用一个或多个游戏验证日志交叉校验运行时 Rule ID：

```powershell
uv run python tools/build_scroll_rule_presets.py `
  --capture tools/captures/scroll_rule_editor_validation.json
```

同一六字段键重复、字段越界、规则数不是三个、同一键在日志中产生不同 Rule ID，或者清单 Rule ID 与日志不一致时，构建都会失败且不会报告成功。

当前脚本是经过验证的预设语料编译器。它不会使用仅按 `preset_id` 查找 Entry 1141 的旧算法，因为该 ID 在归档中不唯一。待游戏的六字段解析函数被完整复现后，可以把归档枚举结果接到同一份清单和验证管线中，而无需修改编辑器读取格式。

## Seed 选择核心

`tools/scroll_rule_selector.py` 离线复现了 `Nioh3.exe+0x1028880` 的确定性核心：

- Entry 1116 的 8 字节表头及 301 条 `0x38` 候选记录；
- `terrain_code & 0x0FFFFFFF` 的 LCG；
- 单精度浮点取整、规则等级约束和五种类别权重；
- 上下文生成的排除选择键。

例如，下面的命令已由游戏内捕获验证：

```powershell
uv run python tools/scroll_rule_selector.py `
  --seed 0x0971DC44 --category 3 --exclude 0x441D --exclude 0xFFFF
```

输出选择键 `A47F, 7878, 4839`，并映射为 Rule ID `03A2, 00AE, 13FF`。

这里的排除键由任务、敌人、同行者和地形上下文产生。上下文构建层尚未离线移植完成，因此当前模块不会声称可以独立枚举全部 `2^28` 个 seed；即使全部枚举，结果也不是有限的内置“预设表”。最终构建方式应当是按用户选择的三个目标规则搜索一个可达六字段组合，再写入现有预设清单。
