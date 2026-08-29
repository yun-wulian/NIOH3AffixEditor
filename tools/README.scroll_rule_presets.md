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

可以使用一个或多个游戏验证日志交叉校验运行时 Rule ID：

```powershell
uv run python tools/build_scroll_rule_presets.py `
  --capture tools/captures/scroll_rule_editor_validation.json
```

同一六字段键重复、字段越界、规则数不是三个、同一键在日志中产生不同 Rule ID，或者清单 Rule ID 与日志不一致时，构建都会失败且不会报告成功。

当前脚本是经过验证的预设语料编译器。它不会使用仅按 `preset_id` 查找 Entry 1141 的旧算法，因为该 ID 在归档中不唯一。待游戏的六字段解析函数被完整复现后，可以把归档枚举结果接到同一份清单和验证管线中，而无需修改编辑器读取格式。
