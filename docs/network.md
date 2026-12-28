# Who Open PA talks to

Every address the app or the brain can contact. `tests/test_network_list.py` fails when the code names a host that is not here.

Open PA has no server, no account and no usage statistics. The app and the brain talk over this computer only.

## During a task

A picture of the screen goes with a list: the names of the buttons and what is in the fields you can see in the app in front. Password fields go as "a password field is here" and nothing more. What is scrolled away, behind another window or black in the picture is left out. A name can be longer than what you see: an icon goes with the name its app gave it. Keys with a known form are hidden.

The list is not kept: not in the receipt, the undo history or the log.

Each receipt names these and counts what they got. If you stop a task just as a request goes out, the receipt may count one that never left. It never counts too few.

| Address | What for | Who starts it |
|---|---|---|
| `api.openai.com`, `api.anthropic.com`, `generativelanguage.googleapis.com`, `openrouter.ai`, `api.deepseek.com`, `ai-gateway.vercel.sh`, `integrate.api.nvidia.com` | The AI you chose: plan, risk check, voice, Live | You start a task or speak |
| `api.typesafe.ai` | The risk check, only if you chose Jev | A task |
| `dashscope-intl.aliyuncs.com` | Live voice, only if you chose Qwen | You start Live |
| A server you typed in | Your own AI, speech or pointer server | A task |
| ChatGPT, through the Codex program | Your ChatGPT plan. Codex makes its own connections | A task |

If an address of your own stands in front of a company, the receipt says "through" that address. A company further down your list is asked only if you allowed it.

## Without a task

| Address | What for | Who starts it |
|---|---|---|
| The AI and risk check you chose | Opening the connection early: one empty request, no key, nothing from the screen | The app after you accepted the company, and again when you start to talk |
| The company of a key (`openrouter.ai`, `api.openai.com` and so on) | Checking a key: the key and nothing else | You press Check or save a key |
| `openrouter.ai`, `ai-gateway.vercel.sh` | The public list of models, without a key | You run `openpa models` |
| Ollama on this computer | The list of local models | You open the AI settings |
| `ollama.com` | A local model. The Ollama program downloads it | You press Download |
| `huggingface.co` and the file server it points to | The on-device speech model, checked against a fixed hash | You press Install |
| `files.pythonhosted.org` (PyPI) | Windows only, once: numpy (13 MB), a part of the speech engine, checked against a fixed hash | You download your first speech model |
| Apple | A speech language for macOS dictation. macOS downloads it | You press Download |
| Microsoft | WebView2, the part of Windows that draws the app's windows. The installer downloads it if your PC doesn't have it, and Windows keeps it up to date | You install the Windows app |
| `api.github.com` | Is there a new version. **Off until you say yes.** Then one request a day at most, for the public list of releases. It doesn't say who you are or which version you have. You get a link, nothing is downloaded | The app, if you turned it on in Settings |
| `github.com`, `objects.githubusercontent.com`, `release-assets.githubusercontent.com` | Installing updates by itself. **Off in this version: nothing is asked** | Nobody |
| ChatGPT, through the Codex program | Is it signed in, and a new sign-in | You open the AI settings or press Sign in |
| ChatGPT, through the Codex program | One short question, "Reply with: ok", nothing from the screen. It counts toward your plan | You allowed ChatGPT and press Try it |

Speech recorded early, before a task begins, is on the receipt of the task it starts. If no task starts there is no receipt.

A program you connect over MCP can see the screen it asks for and can have it checked by the risk check you chose. Each check that goes to a company has its own entry in the history. Looking at the screen on its own has none.

## Opened in your browser

`open` commands and the buttons for getting a key open a page in your browser. The browser makes that connection, not Open PA. "Google ..." and "Search YouTube for ..." open a page of results, so Google gets the words you asked it to search for, as if you had typed them there. Open PA picks no search service that you did not name. Shortcuts for well-known sites are in `src/openpa/open_sites.py`. Key pages: `platform.openai.com`, `console.anthropic.com`, `aistudio.google.com`, `openrouter.ai`, `platform.deepseek.com`, `build.nvidia.com`, `vercel.com`, `ollama.com`. On Windows, on-device speech names Microsoft's download page for a missing part, `aka.ms`.
