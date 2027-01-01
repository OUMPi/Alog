<h1 align="center"><img src="assets/alog.svg" width="40" height="40" alt="" valign="middle"> <span>Alog</span></h1>
<p align="center" lang="en">You have a <strong>Vlog</strong> for your videos,<br>
a <strong>Plog</strong> for your photos.<br>
How about <strong>Alog for your AI chats</strong>?</p>
<p align="center"><strong>English</strong> · <a href="README.zh-CN.md">简体中文</a> · <a href="#introducing-alog">How it works</a></p>
<p>A few days ago, my AI assistant and I were sketching out the architecture of a multi-agent system.</p>
<p>At first, I could walk myself through the whole system from memory.</p>
<p>As we talked, the design went through a few revisions. The next time I tried to explain it from the beginning, I found myself scrolling back through the chat as I went.</p>
<p>It’s a curious thing about building with AI. <strong>The details get clearer and clearer, and the big picture slowly slips out of view.</strong></p>
<p>So I made myself a little secretary.</p>
<p>We talk about architecture, design, and code. We go off on tangents. Dozens of messages later, we change our minds about something we settled yesterday. All the while, Alog sits quietly in the sidebar, piecing together the threads of each discussion.</p>
<p>Little by little, the decisions in <strong>ACCEPTED</strong> become the blueprint for the whole project.</p>
<p>The ideas we carefully weighed and eventually set aside live on in <strong>DECLINED</strong>. Together, they tell the story of how we got here.</p>
<p align="center"><strong>Code has diffs. Why shouldn’t conversations?</strong></p>
<p><img src="assets/decision-replay.gif" alt="Watch what happens when the photo browser switches from a grid to a list." width="100%"></p>
<p><em>Offline replay with a sample conversation, preset classifications and summaries.</em></p>
<p align="center" lang="en"><strong>Let the conversation wander. Keep the whole project in sight. ——Alog</strong></p>
<details>
<summary id="why-log-alog"><strong>Why Alog?</strong></summary>
<p>I first ran into this problem while designing an AI agent.</p>
<p>In a single conversation spanning several days and hundreds of exchanges, I worked with AI on architecture, technology choices, business logic, and implementation details. We proposed ideas, questioned them, revised them, and sometimes started over. Topics overlapped. A decision we thought we’d settled could change dozens of messages later.</p>
<p>At first, whenever we settled on a design, I’d type “Accepted” and ask the AI to add it to the design document.</p>
<p>As the project grew, I kept interrupting the discussion to check the document. Did it capture exactly what I’d agreed to? Did the change conflict with an earlier decision? Had we updated every section it affected?</p>
<p><strong>Some decisions never came with an explicit “yes” or “no.”</strong></p>
<p>A small clarification, a new constraint, or even a discussion about a different topic could change an earlier decision. Those changes were scattered across a growing conversation. It was easy to get caught up in the details, and repeated context compaction could blur the original intent.</p>
<p>I knew the details of whatever we were discussing, yet I found it harder and harder to describe the project as a whole.</p>
<p>That got me thinking.</p>
<p><strong>If code can have diffs, why can’t conversations?</strong></p>
</details>
<h2 id="introducing-alog">Introducing Alog</h2>
<p>Alog is an asynchronous agent that runs alongside your AI coding assistant. After <a href="Codex.md">installing Alog</a>, open <strong>Settings → Hooks</strong> in Codex Desktop. Review Alog’s five hooks and select <strong>Trust</strong> once you’ve confirmed their source.</p>
<p>In a new chat, type <code>@alog</code>. Choose a model from the menu and press Tab to see the reasoning levels it supports. Send your choice on its own to authorize tracking for this conversation.</p>
<p>In <a href="dsh.md">dsh Desktop</a>, type <code>@alog</code> or <code>/alog</code> and choose a model and reasoning level. Once you confirm, Alog catches up on your conversation, starts tracking and opens the sidebar. Type <code>/alogview</code> to open it again.</p>
<p>Keep talking to your AI as usual. There’s no need to tag messages, take notes, or pause the discussion.</p>
<p><em>Agent-to-agent (A2A) messages are currently supported only in offline examples.</em></p>
<p>For each topic, Alog tracks <strong>what you’ve accepted, what you’ve ruled out, and what’s changed</strong>. It uses the surrounding conversation to pick up both explicit decisions and changes implied by your replies.</p>
<p>You might return to a question dozens of messages later or answer it while discussing another topic. Alog brings those exchanges together to keep its understanding of the project up to date. It merges duplicate information, revises outdated conclusions, and reduces contradictions.</p>
<h3 id="two-summaries-two-questions">Two summaries, two questions</h3>
<p>Take Alog’s own design as an example.</p>
<p>🟢 <strong>ACCEPTED</strong> — What does the project look like today, and why did we design it this way?</p>
<blockquote>
<p>Alog updates a summary for each topic in the background. That way, developers can keep track of the whole project as the discussion shifts between topics, without stopping to organize their notes.</p>
</blockquote>
<p>🔴 <strong>DECLINED</strong> — Which approaches did we rule out, and what did we learn?</p>
<blockquote>
<p>I tried asking the AI to update the design document every time I said “Accepted.” Checking each entry interrupted the discussion, and I could still miss changes implied by a later exchange on another topic. I learned that a design can change without anyone explicitly saying yes or no.</p>
</blockquote>
<h3 id="tracking-by-conversation">Tracking by conversation</h3>
<p><strong>Codex Desktop</strong></p>
<p>Type <code>@alog</code>. Press <code>Tab</code> on a model to choose a reasoning level, or on Alog to choose <code>show</code>, <code>sum</code> or <code>off</code>.</p>
<p><img src="assets/alog-en.gif" alt="Type @alog. Press Tab on a model to choose a reasoning level, or on Alog to choose show, sum or off." width="100%"></p>
<p><em>Illustrated walkthrough. Available models, reasoning levels and menu order may vary.</em></p>
<table>
<thead>
<tr class="header">
<th>Command</th>
<th>Action</th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td><code>@alog</code></td>
<td>Choose a model and reasoning level. Send the level on its own to start tracking this conversation.</td>
</tr>
<tr class="even">
<td><code>@alog show</code></td>
<td>Open the sidebar to view the decisions and Alog usage for this conversation.</td>
</tr>
<tr class="odd">
<td><code>@alog sum</code></td>
<td>Refresh the summary for this conversation locally.</td>
</tr>
<tr class="even">
<td><code>@alog off</code></td>
<td>Pause tracking and keep the existing log.</td>
</tr>
</tbody>
</table>
<p><strong>dsh Desktop</strong></p>
<table>
<thead>
<tr class="header">
<th>Command</th>
<th>Action</th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td><code>@alog</code> / <code>/alog</code></td>
<td>Choose a model and reasoning level, or follow your chat model. Confirm to import completed turns and start tracking. API charges may apply.</td>
</tr>
<tr class="even">
<td><code>/alogview</code></td>
<td>Open the sidebar. Click a number to revisit the original exchange.</td>
</tr>
<tr class="odd">
<td><code>/alog check</code></td>
<td>Check whether you can import this conversation and see which turns are available.</td>
</tr>
<tr class="even">
<td><code>/alog import --consent</code></td>
<td>Import the saved conversation once without starting ongoing tracking.</td>
</tr>
<tr class="odd">
<td><code>/alog track start --consent</code></td>
<td>Start tracking. Alog processes the saved history when the next turn finishes.</td>
</tr>
<tr class="even">
<td><code>/alog show</code></td>
<td>Check how many turns Alog has processed and where the document is saved.</td>
</tr>
<tr class="odd">
<td><code>/alog track status</code></td>
<td>Check the tracking status of this conversation.</td>
</tr>
<tr class="even">
<td><code>/alog track stop</code></td>
<td>Stop tracking and keep the existing log.</td>
</tr>
<tr class="odd">
<td><code>/alog track resume --consent</code></td>
<td>After an interruption, check the conversation again, then use this command to resume tracking.</td>
</tr>
</tbody>
</table>
<p><strong>Tracking is off by default.</strong> In Codex, project-wide tracking requires separate authorization. In dsh, setting project preferences leaves tracking off.</p>
<h3 id="tracking-by-project">Tracking by project</h3>
<p><strong>Codex Desktop</strong></p>
<p>Type <code>@alogproj</code> and send a reasoning level on its own to authorize project tracking. Press <code>Tab</code> on AlogProj to select <code>sum</code>, then repeat for <code>show</code>.</p>
<p><img src="assets/alogproj-en.gif" alt="Type @alogproj and send a reasoning level on its own to authorize project tracking. Press Tab on AlogProj to select sum, then repeat for show." width="100%"></p>
<p><em>Illustrated walkthrough. Project tracking needs separate consent. Summaries may use Codex credits.</em></p>
<table>
<thead>
<tr class="header">
<th>Command</th>
<th>Action</th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td><code>@alogproj</code></td>
<td>Choose a model and reasoning level. Send the level on its own to start tracking main conversations in this directory. Conversations you paused individually stay paused.</td>
</tr>
<tr class="even">
<td><code>@alogproj sum</code></td>
<td>Bring together the decisions from authorized conversations and update the project summary.</td>
</tr>
<tr class="odd">
<td><code>@alogproj show</code></td>
<td>Open the sidebar to review the project summary and Alog usage. Select a citation to see the original exchange.</td>
</tr>
<tr class="even">
<td><code>@alogproj off</code></td>
<td>Pause tracking for conversations in the project and stop adding new ones automatically.</td>
</tr>
</tbody>
</table>
<p><strong>dsh Desktop</strong></p>
<table>
<thead>
<tr class="header">
<th>Command</th>
<th>Action</th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td><code>@alogproj</code></td>
<td>Set the default model and reasoning level for Alog in this directory.</td>
</tr>
<tr class="even">
<td><code>/alog handoff include --consent</code></td>
<td>Include this conversation’s imported history in the project handoff. Run the command again after importing new turns.</td>
</tr>
<tr class="odd">
<td><code>/alog handoff show</code></td>
<td>Review what you’ve accepted, declined or left open across conversations. Follow the prompts to see the original exchanges.</td>
</tr>
<tr class="even">
<td><code>/alog handoff exclude</code></td>
<td>Remove this conversation from the handoff without changing its tracking settings.</td>
</tr>
</tbody>
</table>
<p><strong>Dive into the details with AI. Alog keeps the big picture in view.</strong></p>

[Codex source](codex/) · [dsh source](dsh/) · [Build and contribute](CONTRIBUTING.md) · [Alog License](LICENSE.md)
