# Alog 1.1.29 · dsh 桌面本机版

[Download · 下载 dsh-alog-1.1.29.tgz](https://github.com/OUMPi/Alog/releases/download/dsh-v1.1.29-preview.1/dsh-alog-1.1.29.tgz)

If local installation is available, use the plugin installer in dsh Desktop 0.4.0-rc.2 with the TGZ package. Check for `@alog` in a local main conversation. Requires Python 3.12 and Node.js with Zstandard support. Model usage may incur charges.

面向 macOS 上的 DeepSeek Harness Desktop 0.4.0-rc.2、Python 3.12 和支持 Zstandard 的 Node.js。使用 dsh 自己的模型 API。聊天模型和聊天思考强度保持原样，Alog 不复制密钥、不调用 Codex。

若 dsh Desktop 提供本地插件安装入口，请选择 `dsh-alog-1.1.29.tgz`。若当前版本不支持本地包，请勿直接覆盖现有插件目录。启用后，在本地主会话输入 `@alog` 核对入口。模型调用可能产生 API 费用。使用前请阅读[许可](LICENSE.md)。

### Upgrade · 升级

Fully quit and reopen dsh Desktop after installing. In a new local main chat, select `/alog` or `@alog` to choose a model, then its reasoning effort. Use `@alogproj` for project defaults. Choosing a model does not start tracking.

安装后按 ⌘Q 完全退出并重新打开 dsh Desktop。在新建的本地主会话中选择 `/alog` 或 `@alog`，先选模型，再选思考强度。项目默认值使用 `@alogproj`。`dsh-alog` 是安装包名。选择模型不会开启追踪。

## 选择模型

单独输入 `@alog` 设置当前会话，输入 `@alogproj` 设置当前项目默认值。输入 `@alog` 时，菜单中同时列出会话和项目入口。继续输入 `proj` 可只看项目入口。选中对应指令后依次选择模型、思考强度。直接输入完整命令后按回车也可打开选择器。会话入口也支持 `/alog`。

1. **模型**的第一项是「默认 · 跟随会话模型」。其余选项来自 dsh 当前可用的模型目录。单独选择的模型固定用于 Alog。
2. **思考强度**的第一项是「默认 · medium」。下面列出所选模型支持的其他强度。模型不接受 medium 时，需明确选择其支持的选项。可返回上一步更换模型。

在第二步选择后保存。取消、返回或模型校验失败不会提交部分设置。会话设置优先于项目默认设置，`/alog inherit` 可恢复继承。项目设置只影响同一目录下的 Alog 分类，不启动跟踪或批量导入。模型或强度变化后重新检查。

建议新建纯文本主会话，第一轮前选择兼容的聊天模型。更改分类设置不能改变历史消息的来源。

## 导入与查看

1. 在项目主会话中完成一轮或多轮单步纯文本对话。输入 `/alog check` 在本机核对轮次、接口和强度。
2. 输入 `/alog import --consent` 仅授权本次导入。原话保存在本机 `~/.open-loop-tracker/projects/` 的项目专属 dsh 目录。上一轮助手回复与下一条用户反馈配对，脱敏后连同相关待定项交给所选 dsh 接口分类，可能产生 API 费用。
3. 输入 `/alog show` 查看已导入轮次、已分析对数、待定及已确认项数量和文档路径。可在 Finder 按 ⇧⌘G 粘贴路径打开。单轮对话可以生成文档，尚无反馈时不会产生分类请求。
4. 新回合需要再次授权，已导入的历史不会重复导入。遇到中断或分类结果格式错误可核对接口后重试。`/alog help` 显示说明。

默认本地 v4 压缩会话上限为 8 MiB。工具调用、其他斜杠命令、附件、子会话、分支、未完成的回合和来源不明的记录会被拒绝。选择记录在 `~/.open-loop-tracker/dsh-settings/`，使用项目和会话标识的摘要区分范围。

本版使用 dsh 独立运行源和构建清单，无需 Codex 发行包。选择期间切换会话需重新选择。若导入中断，先回原会话查看已导入轮次，再执行本机检查和按次授权。仅供获授权者按照包内 LICENSE.md 使用。

## 可选的持续追踪与项目交接

两项默认关闭。模型偏好和单次导入不会开启它们。原有 v4 主会话、纯文本及服务限制继续生效。

1. 在目标会话执行 `/alog check` 核对范围。确认接受将脱敏片段发给所选 dsh API 及可能产生的费用后，使用 `/alog track start --consent`。下一次正常完成时处理本会话已完成的历史及新增轮次。后续在后台增量处理。
2. 用 `/alog track status` 检查状态，`/alog track stop` 停止后续处理。已提交的历史仍保留，已发出的请求可能计费。宿主重启、异常暂停或模型变化后重新检查，再用 `/alog track resume --consent` 补处理已保存轮次。若宿主事件不可用，可继续按次导入。
3. 逐个进入希望纳入交接的会话，执行 `/alog handoff include --consent` 授权当前已导入的历史。在同一项目用 `/alog handoff show` 查看采纳、否决和待定项，按输出的 `/alog handoff cite` 指令核对原话。新增导入改变历史版本后需重新纳入。在原会话执行 `/alog handoff exclude` 移出交接，追踪开关独立控制。
4. 项目交接在本机汇集已授权材料。查看摘要或原话时，dsh 可能将命令输出保存在当前会话日志里。移出交接后停止后续查询，已显示的副本仍可能留在宿主记录中。相似措辞、不同范围和跨会话相反决定需查看原话判断。切勿仅按记录时间推断谁取代了谁。

## 复盘中的未决项

在本机 Alog.md 中查看「讨论中」及相应轮次。单独列出目前的条件和可核实的摘录，只有明确取舍进入采纳或否决。用户以完整主语和唯一的议题原名明确撤回决定时，该项重新进入讨论。转述、疑问、简称和多项混写无法可靠识别时请核对原记录。撤回替代方案不会自动恢复早先的方案。

只有上一组用户反馈内有唯一可核对的决定、助手本轮提到了同名议题、分类也明确指向该项时，才尝试识别“我撤回上一条决定”这样的简写。若有多项取舍，建议在撤回时写明议题。
