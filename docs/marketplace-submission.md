# 市场收录提交说明

> 分工约定：本仓的 GitHub Release 打包由助手完成；向 SillyTavern 官方内容仓库提交收录 PR 属于外部副作用，由仓库所有者本人处理。本文件只准备条目记录、核对清单与操作步骤，不代开 PR。

## 1. 两条分发渠道

### 1.1 第三方仓库地址安装（当前已可用）

用户在 SillyTavern → **Extensions** → **Install extension** 粘贴仓库地址即可安装，无需任何目录收录：

```text
https://github.com/1-dcjiang/sillytavern-toolbox
```

### 1.2 官方内容仓库收录（可选，需走审核）

官方列表来自 `SillyTavern/SillyTavern-Content` 仓库的 `extensions.json`（由 `generate_index_json.py` 生成 `index.json`）。收录条目会出现在 **Download Extensions & Assets** 的社区分组里。

## 2. 官方收录要求核对

来源：<https://docs.sillytavern.app/for-contributors/writing-extensions/#extension-submissions>

| 要求 | 当前状态 | 备注 |
|---|---|---|
| 开源且使用宽松许可证（AGPLv3 可接受） | ✅ 满足 | 仓库 PUBLIC，`LICENSE` 为 AGPL-3.0 |
| 兼容最新版 SillyTavern，核心变更后可跟进 | ⚠️ 未实测 | 真实宿主加载与上下文字段未验证，见 `UNVERIFIED.md` U-01 / U-02；提交前建议先在真实 ST 实例跑一遍 |
| 文档完善：README 含安装说明、用法示例、功能清单 | ✅ 基本满足 | 见 `README.md` 与 `docs/guide.md`；如审核方要求英文 README，需另补 |
| 不依赖服务端插件才能运行 | ✅ 满足 | 纯浏览器侧 UI 扩展，无 Extras / 服务端模块依赖 |

## 3. 待追加的条目记录

在 `SillyTavern/SillyTavern-Content` 的 `extensions.json` **数组末尾**追加（不含 `tool` 字段：本扩展不提供 function tool）：

```json
{
  "id": "sillytavern-toolbox",
  "type": "extension",
  "name": "Toolbox",
  "description": "Multi-tab side drawer with persistent memory notes, character/World Info overview, quick replies, and chat statistics.",
  "url": "https://github.com/1-dcjiang/sillytavern-toolbox"
}
```

字段口径：

- `id`：扩展文件夹名，与仓库名保持一致 `sillytavern-toolbox`。
- `type`：固定为 `"extension"`。
- `name`：人类可读名称，与 `manifest.json` 的 `display_name` 对应。
- `description`：一句话英文摘要，避免堆砌关键词。
- `url`：本仓主页地址。

## 4. 提交流程（本人执行）

1. 先解除 `UNVERIFIED.md` 中的 U-01 / U-02：在一个可运行的最新版 ST 实例中放入本扩展，确认面板加载、交互、持久化与输入框回填均正常。
2. Fork 上游 `SillyTavern/SillyTavern-Content`。
3. 在 fork 的 `extensions.json` 末尾按第 3 节追加条目。
4. 在 fork 根目录运行生成脚本，刷新 `index.json`：

   ```bash
   python generate_index_json.py
   ```

5. 提交改动并向上游 `main` 分支开 PR，PR 描述附上本仓 README、功能截图与已在最新版 ST 实测通过的说明。
6. 等待维护者审核；若被要求补英文文档或调整描述，按反馈修改后再更新 PR。

## 5. 提交前自检

- [ ] 本仓最新 Release 已发布，版本号与 `VERSION.txt` / `manifest.json` / `package.json` 一致。
- [ ] 真实 ST 实例中加载无控制台异常，三标签可切换，记忆持久化刷新后保留。
- [ ] 上下文字段名在真实 `getContext()` 中核对过（U-02）。
- [ ] README 安装步骤与实际安装链路一致。
- [ ] 条目描述与 `manifest.json` 的 `description` 口径一致。
