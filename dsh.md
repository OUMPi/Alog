# Alog 1.1.35 · dsh Desktop 预览版

[Download · 下载 dsh-alog-1.1.35.tgz](https://github.com/OUMPi/Alog/releases/download/dsh-v1.1.35-preview.1/dsh-alog-1.1.35.tgz)

For DeepSeek Harness Desktop 0.4.0-rc.2 on macOS. Use Python 3.12 and Node.js with Zstandard support. Install the TGZ through the local plugin installer if available, or use the command below. Model usage may incur charges. Read the [Alog License](LICENSE.md) before use.

This preview supports completed, single-step text turns in local v4 main conversations. Start a new conversation if earlier turns used unsupported providers, tools or attachments. Use `/alog check` for a local check and `/alog track stop` to stop tracking. After restarting dsh, use `@alog` to confirm tracking again.

面向 macOS 上的 DeepSeek Harness Desktop 0.4.0-rc.2、Python 3.12 和支持 Zstandard 的 Node.js。使用 dsh 自己的模型 API。聊天模型和聊天思考强度保持原样，Alog 不复制密钥、不调用 Codex。

若 dsh Desktop 提供本地插件安装入口，请选择 `dsh-alog-1.1.35.tgz`。请勿直接覆盖现有插件目录。启用后，在本地主会话输入 `@alog` 核对入口。模型调用可能产生 API 费用。使用前请阅读[许可](LICENSE.md)。

### Install or update · 安装与升级

If you use the bundled macOS CLI, put the package in Downloads and run the command below. If you already installed the plugin through the app, skip this step. Keep the local package in place for future installs.

在 macOS 上，也可以用 dsh 自带的命令行工具安装。将安装包放在「下载」文件夹，运行以下命令。已通过界面安装的用户请跳过这一步。安装后请保留本地包，方便 dsh 重新安装依赖。

```sh
"/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh" plugin --profile desktop add "$HOME/Downloads/dsh-alog-1.1.35.tgz"
```

Fully quit and reopen dsh Desktop after installing. In a new local main chat, select `/alog` or `@alog` to choose a model, then its reasoning effort. Use `@alogproj` for project defaults. Confirm the scope and potential API charges once to import completed text turns, start tracking this chat and open the sidebar. Project defaults alone do not start tracking. Use `/alogview` to reopen the sidebar. The first imported turn waits for feedback. Click a numbered citation to see the original words.

安装后按 ⌘Q 完全退出并重新打开 dsh Desktop。在新建的本地主会话中选择 `/alog` 或 `@alog`，先选模型，再选思考强度。项目默认值使用 `@alogproj`。`dsh-alog` 是安装包名。在思考强度这一步确认范围和费用后，Alog 会自动补录当前主会话、开启持续追踪并打开右侧栏。取消确认不会保存本次选择。

## 原生右侧栏

输入 `/alogview` 选择 Alog，或在右侧栏新标签页中选择 Alog。打开侧栏只查看当前主会话已导入的记录，不会开始采集、调用模型或授权交接。总摘要有内容时显示在 ACCEPTED 顶部。点卡片或摘要旁的数字展开、收起已核对的原话摘录及轮次。

已有对话可以直接补录。新会话会等待第一轮完成，第二轮起可根据反馈分析取舍。导入完成后，可见侧栏每 2.5 秒检查一次是否有更新。隐藏后暂停检查。已有结果加载失败时会注明仍显示上次摘要，可点重试。项目交接仍使用下方的 handoff 命令。

## 选择模型

单独输入 `@alog` 设置当前会话，输入 `@alogproj` 设置当前项目默认值。输入 `@alog` 时，菜单中同时列出会话和项目入口。继续输入 `proj` 可只看项目入口。选中对应指令后依次选择模型、思考强度。直接输入完整命令后按回车也可打开选择器。会话入口也支持 `/alog`。

1. **模型**列表来自 dsh 当前可用的模型目录。当前会话的模型可用时，第一项是「默认 · 跟随会话模型」。单独选择的模型固定用于 Alog。
2. **思考强度**只列出模型支持的选项。优先显示 `medium`，不支持时优先显示模型声明的默认强度。模型没有强度选项时，选择「使用模型自身设置」。已保存的档位失效时，请重新选择。

会话入口在首次确认后自动处理。原会话持续追踪同一模型时，调整思考强度不重复确认。换模型、停止后再开启或重启 dsh 后，请重新选择并确认。取消、返回或模型校验失败不会提交部分设置。会话设置优先于项目默认设置，`/alog inherit` 可恢复继承。项目设置只影响同一目录下的 Alog 分类，不启动跟踪或批量导入。恢复继承或修改项目默认值后，若追踪使用的设置发生变化，受影响的会话会暂停追踪。用 `@alog` 重新确认后继续。

建议新建纯文本主会话，第一轮前选择兼容的聊天模型。更改分类设置不能改变历史消息的来源。

## 手动按次导入与查看

1. 在项目主会话中完成一轮或多轮单步纯文本对话。输入 `/alog check` 在本机核对轮次、接口和强度。
2. 输入 `/alog import --consent` 仅授权本次导入。原话保存在本机 `~/.open-loop-tracker/projects/` 的项目专属 dsh 目录。上一轮助手回复与下一条用户反馈配对，脱敏后连同相关待定项交给所选 dsh 接口分类，可能产生 API 费用。
3. 输入 `/alog show` 查看已导入轮次、已分析对数、待定及已确认项数量和文档路径。可在 Finder 按 ⇧⌘G 粘贴路径打开。单轮对话可以生成文档，尚无反馈时不会产生分类请求。旧会话中误发为普通消息的独立 `@alog` 不参与反馈配对，引文仍标注原会话的轮次。
4. 新回合需要再次授权，已导入的历史不会重复导入。遇到中断或分类结果格式错误可核对接口后重试。`/alog help` 显示说明。

默认本地 v4 压缩会话上限为 8 MiB。工具调用、其他斜杠命令、附件、子会话、分支、未完成的回合和来源不明的记录会被拒绝。选择记录在 `~/.open-loop-tracker/dsh-settings/`，使用项目和会话标识的摘要区分范围。

本版使用 dsh 独立运行源和构建清单，无需 Codex 发行包。选择期间切换会话需重新选择。若导入中断，先回原会话查看已导入轮次，再执行本机检查和按次授权。仅供获授权者按照包内 LICENSE.md 使用。

## 手动管理追踪与项目交接

项目默认偏好和单次导入不会开启持续追踪。项目交接始终单独授权。原有 v4 主会话、纯文本及服务限制继续生效。

日常使用只需 `@alog`。如需手动控制，可按以下方式操作。

1. 在目标会话执行 `/alog check` 核对范围。确认接受将脱敏片段发给所选 dsh API 及可能产生的费用后，使用 `/alog track start --consent`。下一次正常完成时处理本会话已完成的历史及新增轮次。后续在后台增量处理。
2. 用 `/alog track status` 检查状态，`/alog track stop` 停止后续处理。若提示正在停止，请等待状态变为已停止。已提交的历史仍保留，已发出的请求可能计费。宿主重启、异常暂停或模型变化后重新检查，再用 `/alog track resume --consent` 补处理已保存轮次。若宿主事件不可用，可继续按次导入。
3. 逐个进入希望纳入交接的会话，执行 `/alog handoff include --consent` 授权当前已导入的历史。在同一项目用 `/alog handoff show` 查看采纳、否决和待定项，按输出的 `/alog handoff cite` 指令核对原话。新增导入改变历史版本后需重新纳入。在原会话执行 `/alog handoff exclude` 移出交接，追踪开关独立控制。
4. 项目交接在本机汇集已授权材料。查看摘要或原话时，dsh 可能将命令输出保存在当前会话日志里。移出交接后停止后续查询，已显示的副本仍可能留在宿主记录中。相似措辞、不同范围和跨会话相反决定需查看原话判断。切勿仅按记录时间推断谁取代了谁。

## 复盘中的未决项

在本机 Alog.md 中查看「讨论中」及相应轮次。单独列出目前的条件和可核实的摘录，只有明确取舍进入采纳或否决。用户以完整主语和唯一的议题原名明确撤回决定时，该项重新进入讨论。转述、疑问、简称和多项混写无法可靠识别时请核对原记录。撤回替代方案不会自动恢复早先的方案。

只有上一组用户反馈内有唯一可核对的决定、助手本轮提到了同名议题、分类也明确指向该项时，才尝试识别“我撤回上一条决定”这样的简写。若有多项取舍，建议在撤回时写明议题。
