A Nioh 3 绘卷和装备修改器

## 项目范围

本项目提供 Windows 图形界面，用于读取和修改《仁王 3》的装备和绘卷数据。

当前绘卷功能包括：

* 获取游戏中当前选中的绘卷
* 修改 7 个普通词条槽位
* 修改品质和挑战次数
* 修改特殊规则及具体对象
* 搜索和选择敌人组合
* 按规则预算和冲突组过滤自定义规则
* 搜索同时满足规则和敌人组合的种子

修改器还保留装备词条、装备 ID、幻化和地狱深处技能等功能。

## 系统要求

* Windows x64
* .NET 9 Desktop Runtime（发布版本已自带运行时）
* 正在运行的 `Nioh3.exe`
* 读取或修改游戏数据前备份存档

**注意（CAUTION）**：修改游戏数据可能损坏存档。请先复制存档，再执行修改。

## 使用已发布版本

发布文件位于：

```text
bin\Release\net9.0-windows\win-x64\publish-filtered\Nioh3AffixEditor.exe
```

1. 启动《仁王 3》。
2. 打开绘卷或装备列表。
3. 选中目标记录。
4. 启动修改器。
5. 点击刷新获取当前记录。
6. 修改字段。
7. 点击应用。
8. 在游戏中切换记录，然后重新选中目标记录。
9. 检查游戏显示结果。

如果修改器没有获取记录，先在游戏中切换到另一条记录，再重新选中目标记录。

## 绘卷自定义规则

1. 选择敌人组合。
2. 启用自定义规则。
3. 选择规则 1。
4. 选择规则 2。
5. 选择规则 3。
6. 点击应用。

规则 2 和规则 3 会根据已选规则逐级过滤。过滤条件包括等级预算、正负方向、重复项和冲突组。

“（无）”只在当前等级预算可以归零时显示。

选择敌人组合后，应用阶段会搜索同时满足敌人组合和规则的种子。首次搜索可能耗时较长。成功结果会在当前进程中缓存。

敌人搜索结果按以下顺序排列：

1. 敌人数量较少的组合。
2. 查询对象出现较早的组合。
3. 代表种子较小的组合。

详细步骤见 [绘卷修改使用指南.md](绘卷修改使用指南.md)。

## 从源代码构建

### 构建修改器

```powershell
dotnet build Nioh3AffixEditor.csproj -c Release
```

### 构建单文件发布版本

```powershell
dotnet publish Nioh3AffixEditor.csproj `
  -c Release `
  -r win-x64 `
  --self-contained true `
  -o bin/Release/net9.0-windows/win-x64/publish
```

### 运行测试

```powershell
dotnet run --project tests/Nioh3AffixEditor.SmokeTests/Nioh3AffixEditor.SmokeTests.csproj -c Release
uv run python -m unittest tests/test_scroll_environment_presets.py
```

## 数据文件

内置数据位于 `Resources`：

* `scroll_rule_presets.csv`：特殊规则预设
* `scroll_rule_variants.csv`：可选规则和具体对象
* `scroll_rule_candidates.csv`：规则生成候选表
* `scroll_environment_presets.csv`：环境预设
* `scroll_enemy_tables.csv`：敌人生成表
* `scroll_enemy_combinations.csv`：完整敌人显示组合目录

修改器首次运行时，会把可覆盖的数据复制到：

```text
%LOCALAPPDATA%\Nioh3AffixEditor
```

用户可以修改该目录中的 CSV 文件。CSV 读取失败时，修改器使用内置版本。

## 调查工具

`tools` 中保留了调查和构建过程中产生的部分工具。关键工具包括：

* `scroll_enemy_selector.py`：离线解析敌人组合
* `scroll_rule_selector.py`：离线解析特殊规则
* `build_scroll_enemy_combinations.py`：生成带中文名称的敌人目录
* `trace_rule_value_helper.py`：检查特殊规则数值转换
* `verify_scroll_rule_editor.py`：检查游戏内规则编辑结果

运行需要 `uv` 和 Frida。调查脚本必须在游戏运行并加载目标模块后执行。

## 版本限制

当前 RVA 和 AOB 特征码对应调查时的游戏版本。游戏更新后，修改器可能无法获取记录或生成相同结果。

绘卷的规则、敌人和地形共享 28 位种子。修改器不会把它们当成互相独立的字段。

调查结论见：

* `绘卷调查报告.md`
* `绘卷汇编调查方法复盘.md`
