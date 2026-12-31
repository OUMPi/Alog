# Alog 1.1.32

[Download · 下载 Alog-1.1.32.zip](https://github.com/OUMPi/Alog/releases/download/v1.1.32-preview.2/Alog-1.1.32.zip)

Download and extract the ZIP. In the extracted Alog folder, run the commands below with Python 3.11+ and the Codex CLI. Before your first chat, open **Settings → Hooks** in Codex Desktop. Review Alog’s five hooks and select **Trust** once you’ve confirmed that each one runs `capture.py` from the version you installed.

Trusting the hooks does not start tracking. To start tracking, open a new chat, type `@alog` for this conversation or `@alogproj` for the project, select a model and press **Tab**. Send the reasoning level on its own, without any extra text or punctuation. Model usage may incur charges.

本版候选在无法读取模型目录时保留命令入口，待目录恢复后再选模型。暂停与开启交错时优先处理待执行的暂停，如需继续，请等暂停完成后重新开启。旧项目摘要缺少来源核验记录，或来源授权有变化时，需重新执行 `@alogproj sum`，可能消耗额度。此前保存的本机文档仍保留。

**在 Codex Desktop 里找回项目做过的决定、放弃的方案和当时的理由。**

在你授权的会话中，Alog 将助手的建议与随后一条用户回复配对，把有原话支持的取舍写入本机的 `Alog.md`。在侧栏点击引用编号，或用 Tab 选中后按回车，可以核对原话。需要跨会话复盘时，再按项目整合。

| 同一轮讨论 | 侧栏中的结果 |
|---|---|
| 确定保留小节号，方便排练时定位 | **ACCEPTED** · 保留小节号 |
| 否决每个声部单独起页，因为翻页太频繁 | **DECLINED** · 每声部单独起页 |

## 适用范围

这是面向 **macOS 的首个预览版**。需要已登录 ChatGPT 的 Codex Desktop、支持插件的 Codex CLI 和 Python 3.11 及以上版本。实测环境为 Apple 芯片、macOS 27.0.1、Python 3.12.7。分类默认通过当前登录使用 GPT-6.1 Terra 和 medium 思考强度，需有相应模型权限，消耗 Codex 额度。无需另填 API Key。

安装默认不开启采集。开启后，本机保存待处理内容、决定和引文，处理时通过 Codex 发送脱敏后的对话片段和相关摘要。自动脱敏可能遗漏敏感信息。请勿在含密钥、个人隐私或涉密内容的会话中开启。摘要可能漏记或误判，重要取舍请查看原话。

仅供获授权者按[使用许可与分发限制](LICENSE.md)使用。禁止 Anthropic 及 Claude 使用或接入 Alog，含相关数据与中间服务。该限制也适用于测试、存储和分发。

## 首次安装

1. 在 Mac 终端执行 `python3 --version` 和 `codex plugin --help`。确认版本符合要求，并能看到 `marketplace`、`add` 和 `list`。已安装过 Alog 的用户请先看下方升级说明。
2. 使用插件包 `Alog-1.1.32.zip`。解压到本机，例如 `~/Applications/Alog`。文件夹内应有 `.agents`、`plugins` 和 `SHA256SUMS`。源码包用于开发，不能直接当作本地市场。
3. 用当前登录的普通账号在该目录执行以下命令。任一步失败即停止，核对来源和版本。

```sh
cd "$HOME/Applications/Alog" &&
shasum -a 256 -c SHA256SUMS &&
python3 -IB plugins/alog/service.py plugin &&
codex plugin list --marketplace alog-local --json
```

4. 安装程序在 `~/.open-loop-tracker/marketplaces/alog-local` 生成本机市场。确认 Alog、AlogProj 和每个可用模型的会话、项目两条入口均已启用，版本为 `1.1.32`。插件使用本地 MCP 和 Hook，无需另装 Skill。

## 在设置中信任 Alog 的 Hook

首次使用 `@alog` 或 `@alogproj` 前，请先完成这一步。

1. 在 Codex Desktop 打开 **设置 → Hooks**，找到 Alog 的五项 Hook。
2. 核对 `SessionStart`、`UserPromptSubmit`、`Stop`、`Interrupt` 和 `SessionEnd` 的命令，确认每一项都调用当前安装版本的 `capture.py`。
3. 确认来源后，选择 **信任**。如果升级后 Codex 提示重新审核，请先核对新版本的命令。

**信任 Hook 不会自动开启追踪。** 接下来，你可以选择追踪当前会话或整个项目。

## 第一次记录

在目标项目打开一个新聊天，输入 `@` 选择 Alog。每次只发送一个选项，不要附加句号、反引号或其他文字。若宿主要求确认，请在 120 秒内完成，超时后重新发送。工具代发无法授权。

1. 输入 `@alog`，用方向键移到 Alog · GPT-6.1 Terra 或其他可用模型，按 Tab。核对范围与额度后，选择标有「会话」的 medium，单独发送即授权并开启当前会话。
2. 让助手提出两种方案。等答复完整出现，再明确说明采纳或否决哪一项以及理由。首次开启前的答复不回填。
3. 输入 `@alog`，将高亮移到不带模型名的 Alog 行，按 Tab 选 show 并单独发送，打开侧栏并核对用量。模型处理有延迟。收到无法配对提示时，请在原会话直接提问并重述决定。
4. 发送 `@Alog off` 停止该会话的后台。原页检测到停用或失联会隐藏内容和引文。历史及该范围的授权保留，可再次发送 `@Alog show` 查看。关闭侧栏本身不会停止后台。

## 选择模型、思考强度与命令

**会话用 `@alog`，项目用 `@alogproj`。** 输入后，用方向键高亮目标行，看到搜索提示时按 Tab。要查看、整合或暂停，选没有模型名的行。要开启追踪或切换分类模型，选带模型名的行。

| 高亮的行 | 按 Tab 后显示 | 单独发送选项的效果 |
|---|---|---|
| Alog | show、sum、off | 查看、刷新或暂停当前会话 |
| AlogProj | show、sum、off | 查看、整合或暂停当前项目 |
| Alog · 模型名 | 该模型支持的思考强度 | 授权并开启当前会话追踪 |
| AlogProj · 模型名 | 该模型支持的思考强度 | 授权并开启当前项目追踪 |

两个命令入口独立于模型目录。按 Tab 后可继续输入 `show`、`sum` 或 `off` 搜索。浏览、清空草稿、附文和多选都不会执行。宿主可能要求确认工具调用。

模型入口与表单读取同一份 Codex 本机模型目录。只列出当前可见且有受支持思考强度的模型，按版本区分同名模型。可用时优先列出 GPT-6.1 Terra 和 medium。桌面端的实际排序和首屏条数由 Codex 控制。若选项在发送前下架，请重新选择。单独发送强度选项会使用当前 Codex 登录处理脱敏片段，消耗额度。

**范围**　会话选项只授权本聊天。项目选项覆盖同一目录已有及后续符合条件的主会话，单独暂停的会话除外。从启用时起记录。会话设置优先于项目默认值，项目默认值也用于 `@alogproj sum`。更改模型或强度后，下次项目整合会重新生成。聊天模型保持不变。

**纯文字兼容入口**　单独发送纯文字 `@alog` 或 `@alogproj` 后，表单列出本机可用模型，再列出对应强度。项目在表单提交时授权开启。纯文字会话入口首次仍需阅读说明并单独发送 `@Alog 授权并开启`，同一聊天的选择保留 10 分钟。取消、超时或被后续指令取代的选择不会生效。

## 会话侧栏

侧栏按议题列出采纳和否决的决定。点选编号查看原话。

<img src="assets/sidebar.png" width="420" alt="Alog sidebar with synthetic examples · 合成会话侧栏示例">

## 指令速查

| 抽屉命令 | 当前会话 | 当前项目 |
|---|---|---|
| show | `@alog show` 查看本会话摘要和用量 | `@alogproj show` 查看上次项目复盘和累计用量 |
| sum | `@alog sum` 从本会话本地账本刷新摘要，不调用模型 | `@alogproj sum` 整合符合条件的会话，可能消耗额度 |
| off | `@alog off` 仅暂停当前会话 | `@alogproj off` 暂停项目自动接入和全部已登记会话 |

上表的完整文字仍可单独发送。两种范围的 show 和 sum 都不会开启追踪。暂停保留已有记录及对应范围的授权。

## 项目复盘何时有效

用 `@alogproj sum` 按授权整合，再用 `@alogproj show` 查看项目。已知冲突和未决进展单列，展开引文核对会话。源会话决定、引文、讨论状态或授权变化可能使快照失效。旧版回执也需要重新整合。侧栏下次成功核对时隐藏失效内容，重新整合可能产生模型用量。已生成的 Markdown 是本机历史副本，打开文件不会重新核权。请核对最新侧栏，保留带批注的原件，人工检查待合并文件。

## 升级、回退与卸载

- **升级前**先查明运行中的会话和本地市场位置，等待队列处理完毕，记录当前版本与开关状态。保留原市场、插件缓存和 `~/.open-loop-tracker/` 的私有备份。备份可能含原文，禁止提交到仓库。
- **升级时**，Codex 重新安装可能移除旧缓存，仍依赖旧缓存的后台会暂停。先在对应会话或项目暂停采集，再按首次安装步骤校验新包并生成本机模型入口。若有同名预览，先移除对应的预览注册。检查新版本和五项 Hook 后，回到原会话发送 `@Alog` 恢复。旧版共用模板缺少范围，项目自动接入需重新确认。请勿混合不同版本的运行文件。
- **回退时**，先暂停并备份更新后的数据，用原市场恢复旧版并核验。先在副本确认历史可读。保留新版账本，避免旧版覆盖新数据。运行中的服务拒绝直接降级。
- **完整卸载**会影响当前账号中使用该插件的全部项目。确认范围后，在终端将下列路径换成当前安装缓存里的实际路径再执行。该操作停止受管后台并移除插件与市场注册，保留记录及市场源文件。只想暂停时使用对应的 `off` 指令。

```sh
python3 -IB "/插件缓存目录/service.py" unplugin
```

## 常见问题

- **提示「未收到本会话匹配的独立指令」。** 先在 Codex Desktop 的 **设置 → Hooks** 确认 Alog 的五项 Hook 均已受信任。再回到原会话，重新选择并单独发送一个选项。即使只在选项后加一个句号，Alog 也无法识别这条指令。

- **模型列表还没更新。** Alog 控制服务启动时检查 Codex 的 `models_cache.json`，运行期间约每 10 秒检查一次变动。模型增减时同步本机入口，强度在每次查询时读取。新装时若读不到目录，保留两种命令入口。运行中目录缺失或无法解析时，旧模型入口可能暂时可见，无法发起新的授权。请等目录恢复后重新选择。可在 Codex 新聊天里重新打开抽屉。需要手动重试时，用主插件的实际安装路径执行 `python3 -IB "/插件缓存目录/service.py" sync-models`。仅查看候选不会产生模型请求。

- **输入后只看到搜索结果。** 选中插件只将它添加到输入框。确认已点击发送，并检查是否正在等待工具确认。若收到“未提供选择表单”或“选择请求被拒绝”，本次设置没有生效。请核对客户端的表单支持及插件工具权限。无需先发送授权指令。

- **没有侧栏。** 核对插件是否启用、五个 Hook 是否信任、是否在目标聊天直接发送指令。若宿主提示已排队，请等待。加载新版本后可在新聊天检查插件。必要时回原聊天发送 `@Alog show`。
- **没有记录。** 检查授权、上一条助手最终答复及下一条用户提交是否完整。转交正文不会作为用户决定。只有可信的同轮转交标记与最终答复才能参与后续配对。缺少日志时建议直接在主会话提问。
- **连接中断。** 原页先隐藏内容，临时失联且授权有效时会自动重连。后台已经停止时，用新的 `@Alog show` 查看历史。不要公开、转发或复用预览配对地址。
- **想核对批注。** 编辑会话数据目录中的 `Alog.md`。遇到同一行冲突，保留人工版本，自动稿另存 `Alog.pending.md`。手工批注不会提交给分类模型。

