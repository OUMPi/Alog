# Build and contribute · 构建与贡献

[English](#english) · [简体中文](#简体中文)

## English

Choose the desktop you want to improve. Each directory contains the runtime and its own build script. Use a fresh checkout on macOS with Python 3.12 and `shasum`. Run either command from the repository root. Building does not install the plugin or start a desktop service.

```sh
python3 -B codex/build.py
python3 -B dsh/build.py
```

| Desktop | Output for this preview | Installation |
| --- | --- | --- |
| Codex | `codex/dist/Alog-1.1.32.zip` | [Codex](Codex.md) |
| dsh | `dsh/dsh-alog-1.1.35.tgz` | [dsh](dsh.md) |

Keep previous builds elsewhere before rebuilding the same version. Codex refuses to overwrite an archive. dsh accepts an existing archive only when its bytes match.

For the dsh offline checks, use Node.js 24 with Zstandard support and Python 3.12. Install React, React DOM and jsdom as local test dependencies. The tests use fictional chats and a simulated model. They do not launch a desktop service.

```sh
npm install --no-save --no-package-lock react@19.2.6 react-dom@19.2.6 jsdom@29.1.1
work=$(mktemp -d)
tar -xzf dsh/dsh-alog-1.1.35.tgz -C "$work"
node dsh/test-picker.mjs "$work/package"
ALOG_SAMPLE="$work/sample.json" node dsh/test-sidebar.mjs "$work/package"
node dsh/test-panel.cjs "$work/package" "$work/sample.json"
```

### Where to make changes

| Feature | Codex | dsh |
| --- | --- | --- |
| Model and reasoning choices | [Catalog](codex/model_picker.py) and [menu](codex/project_menu.py) | [Client](dsh/client.js) |
| Host integration | [Marketplace](codex/plugin_host.py) and [commands](codex/control.py) | [Registration](dsh/index.js) and [commands](dsh/host.js) |
| Decision summaries | [Panel](codex/panel.html) and [project](codex/project.py) | [Bridge](dsh/bridge.py) and [runtime](dsh/runtime/) |

For example, when changing the model picker, use a fictional catalog with one model supporting two reasoning levels. Check both the conversation and project menus. Repeat with an empty catalog. Report the choices you expected and what appeared.

1. [Open an issue](https://github.com/OUMPi/Alog/issues) with the desktop version, steps to reproduce, and expected and actual results. Use fictional conversations.
2. Fork the repository, create a branch, and make one focused change. If adding a runtime file, update the package file list. Build the affected plugin and check the archive contents.
3. Open a pull request against `main`. Include your example, results, and any untested behavior. For interface changes, include before and after screenshots at the same size. Leave generated archives out of the pull request.

The [Alog License](LICENSE.md) permits non-commercial modification and distribution with the full notice and restrictions preserved. Commercial use requires separate written permission. The restrictions on Anthropic and Claude also apply to contributions and data processing.

## 简体中文

在 macOS 上准备 Python 3.12 和 `shasum`。从新检出的仓库根目录执行上方对应的构建命令。两个插件可以独立构建，构建过程不会安装插件或启动桌面服务。重新构建同一版本时，请先移走旧包。Codex 不覆盖已有压缩包，dsh 只接受内容完全一致的同名包。

dsh 的离线用例见上方第二组命令。使用支持 Zstandard 的 Node.js 24 和 Python 3.12。测试使用合成对话和模拟模型，不启动桌面服务。

修改模型与思考强度菜单时，Codex 从 [model_picker.py](codex/model_picker.py) 和 [project_menu.py](codex/project_menu.py) 入手，dsh 从 [client.js](dsh/client.js) 入手。新增运行文件时，同步更新打包清单。

1. 在 [Issues](https://github.com/OUMPi/Alog/issues) 写明桌面端版本、复现步骤、预期结果和实际表现。请使用合成对话。
2. Fork 仓库并创建分支，每次聚焦一项改动。构建对应插件并核对包内容。例如，调整菜单时，用一个支持两档思考强度的虚构模型检查会话和项目入口，再用空目录复测。
3. 向 `main` 提交 Pull Request，附上示例、验证结果和未验证项。界面调整请附同尺寸的前后截图。提交时请排除构建产物。

[Alog 定制许可](LICENSE.md)允许非商业修改和分发，须保留完整版权声明、许可和限制。商业使用需另获书面授权。贡献及数据处理也须遵守对 Anthropic 和 Claude 的限制。
