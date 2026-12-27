# How Open PA compares

Checked on 27 December 2026, by reading the code, open pull requests and issues of four open-source projects, not only their front pages.

| Project | Version read |
|---|---|
| Freefall (Open PA is built on it) | 39a6b9e, 27 December 2026 |
| OpenUltron | f412cac, 27 December 2026 |
| OpenJarvis | d5ec4b2, 26 December 2026 |
| NOCA | 0807956, 23 December 2026 |

"Not found" means we searched and did not see it. It does not prove that nobody has it. Short paths start in the main source folder of each project (`src/ultron/`, `src/openjarvis/`, `src/freefall/`).

## The table

| Promise | Freefall | OpenUltron | OpenJarvis | NOCA |
|---|---|---|---|---|
| 1. Undo saved before each action | Planned | Not found | Partly | Partly |
| 2. Undo a whole task | Not found | Not found | Not found | Not found |
| 3. Checks for your own edits before undoing | Not found | Not found | Not found | Not found |
| 4. Asks only when something can't be undone, by fixed rules | Partly | Partly | Partly | Partly |
| 5. A yes is for one exact action | Partly | Partly | Partly | Exists |
| 6. Limits taken from your own words | Not found | Partly | Not found | Not found |
| 7. Plain receipt of changes and of what was sent to which AI | Planned | Partly | Partly | Partly, more planned |
| 8. Recovery after a crash | Planned | Not found | Partly | Exists |
| 9. Folder tidying with undo | Not found | Not found | Not found | Not found |
| 10. Demo with no login | Exists | Not found | Not found | Not found |
| 11. No hidden switch to another AI | Partly | Partly | Partly | Exists |

## Evidence

**1. Undo saved before each action**
- Freefall: "undo" only presses the app's own undo keys (`src/freefall/instant.py:107`). Issue 133 asks for more; pull requests 270 and 1171 are open and cover the last typing or edit.
- OpenUltron: no undo in the PC tools. Moving a file needs a yes (`server/assistant_tools.py:820`) but has no way back.
- OpenJarvis: the patch tool keeps a `.bak` copy first (`tools/apply_patch.py:352`), with no undo command. Its learning part can roll back its own changes.
- NOCA: file transfers set the old file aside first (`agent/src/noca_agent/transfer.py:226`). Its guide says a failure does not undo earlier steps (`controllers/docs/computer.md`, "Reading a partially executed batch").

**2, 3 and 9. Undo a whole task, checks for your edits, tidying with undo**
- Not found in the code, issues or pull requests of any of the four.

**4. Asks only when something can't be undone**
- Freefall says this too: "Asks only before what you cannot undo" (`README.md`, Safety). It uses fixed always-ask rules plus a risk score from a model.
- OpenUltron: fixed word lists for risky clicks and keys (`server/desktop_control.py:179`), not based on what can be undone.
- OpenJarvis: a few tools ask (`tools/shell_exec.py:163`). The proactive agent takes the risk level from the model (`agents/proactive_agent.py:489`, issue 1604).
- NOCA: asks for everything that is not read-only (`agent/src/noca_agent/executor.py:139`), or the user approves tools for the whole task.
- Open PA's difference: the rule is "do we hold a way back?", and the model can only make it stricter.

**5. A yes is for one exact action**
- NOCA: a yes is tied to a digest of the exact call (`internal/mcphost/authorization.go`, `internal/harnesscli/mcp_authorization.go:153`), with tests.
- Freefall: a yes is for one line, and an old target is refused (`server/dispatch.py:406`).
- OpenUltron: one waiting action per conversation, checked again after the yes (`server/desktop_control.py:985`), and dropped after 120 seconds.
- OpenJarvis: a yes is tied to a stored action that runs out (`tools/approval_store.py:188`).

**6. Limits taken from your own words**
- OpenUltron: opens a site without asking only if you named it (`server/pc_control.py:525`), and saves reminders or notes only if you asked (`server/assistant_tools.py:9`).
- Open PA covers apps, folders, sites, email addresses and phone numbers, for clicks and typing too.
- Not found in the other three.

**7. Plain receipt**
- Freefall: a history view exists, and its guide says what leaves the computer. A receipt is asked for in issue 144; pull requests 499 and 2572 are open.
- OpenUltron: a list of recent actions (`server/ultron_safety.py:348`).
- OpenJarvis: a log that shows edits to it (`security/audit.py`).
- NOCA: an audit record for each step (`agent/docs/guides/budgets-and-audit.md`). A plain-language one is asked for in issue 157.
- A receipt that lists both the changes and what was sent to which AI was not found.

**8. Recovery after a crash**
- NOCA: continues a cut-off task from its last saved step (`agent/src/noca_agent/orchestrator.py:245`). Open PA does not do this.
- OpenJarvis: saves the state of long-running agents (`agents/manager.py:377`).
- Freefall: planned for saved routines (issue 774, pull request 807).
- OpenUltron: a waiting question is lost on restart, which is the safe side (`server/ultron_brain.py:158`). No recovery was found.
- Open PA lets you undo or keep what a cut-off task did. That was not found in the four.

**10. Demo with no login**
- Freefall: yes (`README.md`, "See it work first" and Demo), with no key and no network. It does not show undo.

**11. No hidden switch to another AI**
- Freefall: a service that is not allowed is refused, never replaced (`src/freefall/safety/egress.py`). A cut-off cloud voice may go on in the voice on the Mac (issue 1612). With no key for the chosen speech service, voice goes to the company of the main AI, and only a start-up note says so (`src/freefall/cli.py`, `serve_notes`).
- Open PA has that same speech switch today (bug OPA-voice-2). Do not claim this promise until it is fixed.
- NOCA: no automatic switch was found in its router or agent.
- OpenUltron: uses the local model when the cloud fails (`server/ultron_brain.py:116`), and its window shows which one answered.
- OpenJarvis: with a default engine it may choose another one and writes that in the log (`engine/_discovery.py:181`). An engine you name is never replaced.

## Where Open PA is not unique

- A yes tied to one exact action: NOCA has it.
- Going on after a crash: NOCA does more than we do.
- A demo with no login: Freefall has it.
- No hidden switch: none was found in NOCA, and ours is not finished.
- "Asks only before what you cannot undo": Freefall uses nearly the same words.
- Voice, screen control and stop keys: these come from Freefall.

## What is safe to say

Once the undo work is on the main branch:

- "Undo a whole task, not just the last step. Not found in these four projects on 27 December 2026."
- "Open PA checks whether you changed something yourself before it undoes. Not found in these four projects on 27 December 2026."
- "Tidy a folder and put everything back. Not found in these four projects on 27 December 2026."
- "One plain receipt shows what changed and what was sent to which AI. Not found in these four projects on 27 December 2026."
- "After a crash you choose: undo it or keep it. Not found in these four projects on 27 December 2026."

Say these without comparing: a yes for one exact action, limits from your own words, no-login demo.

Do not say "undo for every action". A sent message, a payment or an emptied Trash can't be undone. Say "undo for what can be undone, and a question before the rest".

## State of Open PA on this date

Undo, receipts, limits from your words, tidying and the undo demo are in the branch `undo-brain`, with tests, and not yet on the main branch. The free AI order and its settings are in the branch `providers`.
