<h1 align="center"><img src="assets/alog.svg" width="40" height="40" alt="" valign="middle"> <span>Alog</span></h1>
<p align="center" lang="zh-CN">视频有 <strong>Vlog</strong>，照片有 <strong>Plog</strong>。<br>
和 AI 的对话呢？有 <strong>Alog</strong>。</p>
<p align="center"><a href="README.md">English</a> · <strong>简体中文</strong> · <a href="#认识-alog">查看用法</a></p>
<p>前几天，我和 AI 一起讨论一个多智能体系统的架构设计。</p>
<p>起初，单凭印象，我就能讲清楚整个系统是如何运转的。</p>
<p>可随着讨论的深入，最初的设计也几经修改。再想从头讲一遍，我就得一边讲，一边往回翻聊天记录了。</p>
<p>和 AI 一起创造东西时，我们似乎很容易陷入这样的境地。<strong>每一个细节都越来越清晰，整个项目的轮廓却越来越模糊。</strong></p>
<p>于是，我给自己找了一位小书记员。</p>
<p>我们聊架构，聊设计，聊实现，偶尔跑题，又在几十轮之后推翻昨天的决定。Alog 就在一旁，安静地把散落在对话各处的议题一点点梳理清楚。</p>
<p>渐渐地，<strong>ACCEPTED</strong> 里留下的，便是整个项目的蓝图。</p>
<p>而 <strong>DECLINED</strong> 里那些曾经认真考虑过、最终又放下的方案，讲述了我们是怎样一步步走到今天的。</p>
<p align="center"><strong>代码有 diff，对话为什么不能也有？</strong></p>
<p align="center" lang="en"><strong>Let the conversation wander. Keep the whole project in sight. ——Alog</strong></p>
<p align="center"><strong>思绪无拘，全局尽收眼底。</strong></p>
<p><img src="assets/decision-replay-zh.gif" alt="同一个议题改了主意，看看 ACCEPTED 和 DECLINED 怎样更新。" width="100%"></p>
<p><em>合成对话离线回放，使用预设分类和摘要。</em></p>
<details>
<summary id="为什么做-alog"><strong>为什么做 Alog？</strong></summary>
<p>我在设计一个 AI 智能体项目时，逐渐意识到了这个问题。</p>
<p>在一个持续数天、包含数百轮交互的会话中，我与 AI 共同讨论架构设计、技术选型、业务逻辑和工程实现。我们不断提出方案、质疑、修改、推翻，再重新达成共识。不同的议题相互交织，已经确定的设计也可能因为后续讨论而发生变化。</p>
<p>最初，我采用了一种简单的方法。每当一项设计得到确认，我就回复「采纳」，并要求 AI 将其归档到设计文档中。</p>
<p>但随着项目逐渐深入，这种方式变得低效、不够直观，也容易出错。我需要频繁中断正在进行的讨论，检查归档内容是否准确、完整，是否与此前的设计存在冲突，以及某项修改是否已经同步到其他相关部分。</p>
<p><strong>更重要的是，我发现并非所有决策都会以「采纳」或「否决」的形式出现。</strong></p>
<p>一句看似普通的补充、一项新增的约束，甚至对另一个议题的讨论，都可能隐含着对既有设计的修改。</p>
<p>这些变化散落在漫长的会话中。随着上下文不断增长，注意力很容易被局部的细枝末节占据，而反复的上下文压缩又可能进一步加剧信息的失真。</p>
<p>渐渐地，我发现自己对每一个正在讨论的细节都十分熟悉，却越来越难以完整地描述整个项目。</p>
<p>于是，我开始思考一个问题。</p>
<p><strong>既然代码可以有 diff，为什么会话不能有 diff？</strong></p>
</details>
<h2 id="认识-alog">认识 Alog</h2>
<p>Alog 是一个运行在 AI 编程环境中的异步代理。<a href="Codex.md">安装 Alog</a> 后，先打开 Codex Desktop 的 <strong>设置 → Hooks</strong>，核对 Alog 的五项 Hook，确认来源后选择<strong>信任</strong>。</p>
<p>在新会话中输入 <code>@alog</code>，从抽屉里选中一个模型，按下 Tab，就能看到这个模型支持的思考强度。选择合适的强度，单独发送这一选项，即可授权并开启当前会话的追踪。</p>
<p>如果你使用的是 <a href="dsh.md">dsh Desktop</a>，同样可以输入 <code>@alog</code> 或 <code>/alog</code>，选择模型和思考强度。确认后，Alog 会补录已有的对话，开启追踪并打开右侧栏。想再看时，输入 <code>/alogview</code>。</p>
<p>接下来，你可以像往常一样与 AI 交流，无需额外标记、手动整理或中断讨论。</p>
<p><em>目前，Agent 之间的消息（A2A）仅用于离线演示。</em></p>
<p>Alog 在后台按议题跟踪<strong>采纳、否决与变更</strong>。它会结合上下文，识别你明确表达的决定和回复中隐含的变化。</p>
<p>同一个问题可能隔了几十轮才再次出现，也可能在讨论其他议题时有了新答案。Alog 会综合这些上下文，持续更新对整个项目的理解，合并重复内容、修订过时结论，减少前后矛盾。</p>
<h3 id="两份摘要两个问题">两份摘要，两个问题</h3>
<p>以 Alog 自身的设计为例。</p>
<p>🟢 <strong>ACCEPTED</strong>　这个项目现在是什么样的，为什么这样设计？</p>
<blockquote>
<p>Alog 在后台按议题持续更新摘要。这样，即使讨论在多个议题间来回切换，开发者也能随时掌握项目全局，无需停下来整理记录。</p>
</blockquote>
<p>🔴 <strong>DECLINED</strong>　我们放弃了哪些方案，从中学到了什么？</p>
<blockquote>
<p>我试过每次说「采纳」后都让 AI 归档。反复核对记录打断了讨论，仍然容易漏掉后续变更。我从中意识到，即使没人再说一次「采纳」，一句补充说明也可能改变原先的决定。</p>
</blockquote>
<h3 id="会话级追踪">会话级追踪</h3>
<p><strong>Codex Desktop</strong></p>
<p>输入 <code>@alog</code>，在模型行按 <code>Tab</code> 选思考强度。在 Alog 行按 <code>Tab</code> 选 <code>show</code>、<code>sum</code> 或 <code>off</code>。</p>
<p><img src="assets/alog-zh.gif" alt="输入 @alog，在模型行按 Tab 选思考强度。在 Alog 行按 Tab 选 show、sum 或 off。" width="100%"></p>
<p><em>操作示意。模型、强度及排列顺序以你的 Codex 为准。</em></p>
<table>
<thead>
<tr class="header">
<th>命令</th>
<th>作用</th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td><code>@alog</code></td>
<td>选择模型和思考强度，单独发送所选强度，开启当前会话的追踪。</td>
</tr>
<tr class="even">
<td><code>@alog show</code></td>
<td>打开侧栏，查看当前会话的记录和 Alog 用量。</td>
</tr>
<tr class="odd">
<td><code>@alog sum</code></td>
<td>在本机刷新当前会话的摘要。</td>
</tr>
<tr class="even">
<td><code>@alog off</code></td>
<td>暂停追踪当前会话，保留已有记录。</td>
</tr>
</tbody>
</table>
<p><strong>dsh Desktop</strong></p>
<table>
<thead>
<tr class="header">
<th>命令</th>
<th>作用</th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td><code>@alog</code> / <code>/alog</code></td>
<td>选择模型和思考强度，也可以跟随当前会话的模型。确认后补录已完成的对话并开启追踪，可能产生 API 费用。</td>
</tr>
<tr class="even">
<td><code>/alogview</code></td>
<td>打开右侧栏。点击数字，回看当时的原话。</td>
</tr>
<tr class="odd">
<td><code>/alog check</code></td>
<td>检查当前会话能否导入，查看可用轮次。</td>
</tr>
<tr class="even">
<td><code>/alog import --consent</code></td>
<td>一次性导入当前会话已保存的内容，不开启持续追踪。</td>
</tr>
<tr class="odd">
<td><code>/alog track start --consent</code></td>
<td>开启持续追踪，从下一轮对话结束时开始整理已有记录。</td>
</tr>
<tr class="even">
<td><code>/alog show</code></td>
<td>查看已导入的轮次、整理进度和文档位置。</td>
</tr>
<tr class="odd">
<td><code>/alog track status</code></td>
<td>查看当前会话的追踪状态。</td>
</tr>
<tr class="even">
<td><code>/alog track stop</code></td>
<td>停止追踪，保留已有记录。</td>
</tr>
<tr class="odd">
<td><code>/alog track resume --consent</code></td>
<td>中断后重新检查会话，再用此命令恢复追踪。</td>
</tr>
</tbody>
</table>
<p><strong>追踪默认关闭。</strong> 在 Codex 中，开启项目追踪需单独授权。在 dsh 中，设置项目偏好不会自动开启追踪。</p>
<h3 id="项目级追踪">项目级追踪</h3>
<p><strong>Codex Desktop</strong></p>
<p>输入 <code>@alogproj</code>，选择模型和强度，单独发送以授权项目追踪。在 AlogProj 行按 <code>Tab</code>，先选 <code>sum</code> 整合，再选 <code>show</code> 查看。</p>
<p><img src="assets/alogproj-zh.gif" alt="输入 @alogproj，选择模型和强度，单独发送以授权项目追踪。在 AlogProj 行按 Tab，先选 sum 整合，再选 show 查看。" width="100%"></p>
<p><em>操作示意。项目追踪需单独授权，整合可能消耗 Codex 额度。</em></p>
<table>
<thead>
<tr class="header">
<th>命令</th>
<th>作用</th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td><code>@alogproj</code></td>
<td>选择模型和思考强度，单独发送所选强度，即可开启当前目录下主会话的追踪。已单独暂停的会话仍保持暂停。</td>
</tr>
<tr class="even">
<td><code>@alogproj sum</code></td>
<td>整合已授权会话中的记录，更新项目摘要。</td>
</tr>
<tr class="odd">
<td><code>@alogproj show</code></td>
<td>打开侧栏，查看项目摘要和 Alog 用量，点击引用编号可回看原话。</td>
</tr>
<tr class="even">
<td><code>@alogproj off</code></td>
<td>暂停追踪已纳入项目的会话，也不再自动接入新会话。</td>
</tr>
</tbody>
</table>
<p><strong>dsh Desktop</strong></p>
<table>
<thead>
<tr class="header">
<th>命令</th>
<th>作用</th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td><code>@alogproj</code></td>
<td>为同一目录下的会话设置 Alog 默认使用的模型和思考强度。</td>
</tr>
<tr class="even">
<td><code>/alog handoff include --consent</code></td>
<td>将当前会话已导入的记录纳入项目交接。导入新内容后，需再次执行这条命令。</td>
</tr>
<tr class="odd">
<td><code>/alog handoff show</code></td>
<td>查看各会话中采纳、否决和仍在讨论的事项，按提示可回看原话。</td>
</tr>
<tr class="even">
<td><code>/alog handoff exclude</code></td>
<td>将当前会话移出项目交接，不改变这个会话的追踪状态。</td>
</tr>
</tbody>
</table>
<p><strong>你只管和 AI 深入细节，Alog 帮你掌握全局。</strong></p>

[Codex 源码](codex/) · [dsh 源码](dsh/) · [构建与贡献](CONTRIBUTING.md) · [Alog 定制许可](LICENSE.md)
