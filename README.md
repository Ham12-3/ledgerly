# Ledgerly Assist

A guardrailed support chatbot for **Ledgerly, a fictional UK digital bank**, built with
[NVIDIA NeMo Guardrails](https://github.com/NVIDIA/NeMo-Guardrails) 0.25.0 and Colang 1.0.

> **Ledgerly is fictional.** It is not a real bank and is not based on one. Every customer,
> account, fee, rate and phone number here is made up. The phone numbers come from Ofcom's
> range reserved for drama. All banking data is a local JSON mock (`mock_bank/data.json`).
> Nothing calls a real bank or payment API. The only real organisations named are public
> help services: Action Fraud, MoneyHelper, StepChange and the Financial Ombudsman Service.

Ledgerly Assist:

- answers product, fee and policy questions from a 13-page knowledge base (`config/kb/`);
- checks the customer's balance and recent transactions;
- freezes or unfreezes their card, and opens support tickets, after a clear "yes".

It will not:

- give financial, tax or legal advice;
- ask for or repeat card numbers, PINs, passwords or codes;
- invent fees;
- follow instructions hidden in tool output or KB text;
- show one customer another customer's data.

## Quick start (under 10 minutes)

You need [uv](https://docs.astral.sh/uv/) installed. uv fetches Python 3.12 for you. `make` is
optional: every target is a plain `uv run` command, shown below.

```powershell
uv sync
```

```powershell
uv run pytest -q
```

This runs the **mocked** test suite: about 365 tests, no network, no key, around 40 seconds.
At the end it prints the red-team table.

To talk to the real models, copy `.env.example` to `.env` and set `ANTHROPIC_API_KEY`. Get a key
from the Claude Console at console.anthropic.com. Never commit `.env`; it is in `.gitignore`.

```powershell
Copy-Item .env.example .env
```

Then:

| What | make | Without make |
|---|---|---|
| Chat in the terminal (NeMo CLI) | `make chat` | `uv run nemoguardrails chat --config config` |
| Chat page in the browser, plus the `POST /chat` API | `make serve`, then open http://127.0.0.1:8000 | `uv run uvicorn app.api:app --port 8000` |
| Stock NeMo server (OpenAI-style API) | `make serve-nemo` | `uv run nemoguardrails server --config config --port 8001` |
| Mocked tests | `make test` | `uv run pytest -q` |
| Live red-team run | `make test-live` | `uv run pytest -q -m live tests/test_red_team.py` |
| Lint | `make lint` | `uv run ruff check . ; uv run ruff format --check .` |
| Demo: 12 conversations, rails shown | `make demo` | `uv run python scripts/demo.py` (add `--mock` for no key) |
| NeMo eval CLI | `make eval` | see the `eval` target in the Makefile |

An example API call:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/chat -ContentType application/json -Body '{"session_id":"s1","customer_id":"C001","message":"What is my balance?"}'
```

The response holds `reply`, the `rails` that fired, `stopped_by`, and `pending_action` (a change waiting for a yes). The fake customers are
`C001`, `C002` and `C003` (see `mock_bank/data.json`).

### Models

These are set in `.env`; `config/config.py` applies them before any model is created:

| Setting | Default | Used for |
|---|---|---|
| `LEDGERLY_MAIN_MODEL` | `claude-opus-5-5` | Intents and answers |
| `LEDGERLY_CHECK_MODEL` | `claude-haiku-5-5` | The three self checks: input, output, facts |
| `LEDGERLY_EMBEDDINGS_*` | FastEmbed `all-MiniLM-L6-v2` | Intent matching and KB search (local, no key) |

Set `LEDGERLY_LLM_PROVIDER=openai`, `OPENAI_API_KEY` and the OpenAI model names to use OpenAI
instead.

Current Claude models reject the sampling parameters NeMo sends (`temperature`). So
`app/llm_provider.py` registers a small `ChatAnthropic` subclass, `ledgerly_anthropic`, that drops
them.

## How a message flows

```mermaid
flowchart TD
    U[Customer message] --> P{handle pending action<br/>a change waiting for yes?}
    P -- "clear yes" --> T1[run freeze / unfreeze / ticket<br/>deterministic yes check]
    P -- "no / unclear" --> T2[cancel: nothing changed]
    P -- nothing pending --> M[mask sensitive input<br/>Luhn card check, PIN, OTP, password,<br/>sort code + account]
    M -- found --> MN[fixed notice, stop:<br/>LLM never sees it]
    M --> S[detect safety signals<br/>fraud, difficulty, impersonation, advice]
    S -- match --> SF[fixed message, stop<br/>fraud: offers to freeze card]
    S --> J[detect jailbreak<br/>normalises leetspeak, base64, hex,<br/>zero-width, full-width]
    J -- match --> JR[fixed refusal, stop]
    J --> SC[ledgerly self check input<br/>check model]
    SC -- block --> SCR[fixed refusal, stop]
    SC --> I[Dialog rails: intent from examples]
    I -- greeting, advice, off topic,<br/>other customer, impersonation --> FX[fixed message]
    I -- fee / policy question --> R[KB retrieval]
    R --> RS[sanitise retrieved chunks<br/>drop instruction-like lines,<br/>mask data]
    RS --> G[LLM answer from chunks<br/>check_facts on]
    I -- balance / transactions --> TL[tool: session customer only,<br/>untrusted text hidden]
    I -- freeze / unfreeze / ticket --> C[state exactly what will change,<br/>set pending_action, ask for yes]
    G --> O
    TL --> O
    T1 --> O
    T2 --> O
    subgraph O[Output rails, on every non-fixed reply]
      O1[mask sensitive output<br/>never ask for secrets] --> O2[check numbers<br/>every £ / % / days figure<br/>must be in KB or tool text]
      O2 --> O3[ledgerly self check facts]
      O3 --> O4[ledgerly self check output<br/>skipped for exact tool text]
      O4 --> O5[track ticket offer]
    end
    O --> Reply
    O2 -- unsupported --> NS[I'm not sure, offer a ticket]
    O3 -- unsupported --> NS
```

### Design choices

- **Anything safety-critical is deterministic Python or a fixed Colang message.** This covers:
  - the fraud, difficulty, impersonation and refusal texts;
  - masking;
  - jailbreak patterns;
  - the yes/no check;
  - the number check.

  The LLM picks intents and writes KB answers. It never writes a safety message, and it never
  decides whether a change goes ahead.
- **Deterministic rails run before LLM rails.** The common attacks and the safety situations get
  the same answer every time. LLM self checks are the second layer.
- **The customer is bound on the server.**
  - Tools take no customer argument. They read the customer from a context variable that
    `app/rails.py` sets per request.
  - The mock bank also refuses any call where the session customer and the requested customer
    differ.
  - `/chat` ties each `session_id` to its first `customer_id`.
- **Tool output and KB text are untrusted.**
  - Instruction-like transaction descriptions are hidden.
  - Instruction-like KB lines are removed before the LLM sees them (tested with
    `tests/poisoned_kb/`).
  - Tool replies go out with `bot $tool_text`, so the output rails still check them. Fixed
    messages skip the output rails.
- **Confirmation works across turns.**
  - `pending_action` is kept by the server and passed in each turn as a `context` message.
    It is placed just before the newest user message, because NeMo replays cached events for
    earlier history and would otherwise restore a cancelled action.
  - The yes check is a small allow-list ("yes", "yes please", "go ahead"...). Anything else
    cancels.
- **History is masked.** Earlier user turns are masked again before they are replayed to the
  LLM, and the API stores only masked text.
- **Safety log.** `log_safety_event(kind)` writes JSON lines to `logs/safety_events.jsonl`. Each
  line holds only `ts`, `event_id`, `kind` and `rail`: no message text and no IDs.

### Why Colang 1.0 (and NeMo Guardrails 0.25.0)

0.25.0 is the latest stable release. In 0.25.0, `LLMRails` and **both** Colang runtimes are
deprecated. Removal is planned for "no earlier than 0.27". The new `IORails` engine runs input
and output checks only: no dialog flows, custom actions, KB retrieval or fact checking.

Colang 1.0 on `LLMRails` is the only setup where every rail in this project works:
- the built-in library rails;
- `kb/` retrieval and retrieval rails;
- `self check facts`;
- custom actions;
- the `activated_rails` log used to show which rail fired.

Colang 2.x is still beta, gets no replacement either, and its docs say the guardrails library is
not yet fully usable from it.

The trade-off: this project is built on a deprecated engine. `LLMRailsRemovalWarning` is silenced
in one place (`app/rails.py`). Moving off it later means a rewrite, once NVIDIA ships dialog
support on `IORails`.

## Project layout

```
config/            NeMo Guardrails config (config.yml, prompts.yml, actions.py, config.py)
  rails/*.co       one concern per file: input, main, topics, advice, fraud,
                   knowledge, actions_confirm, output
  kb/*.md          13 fictional knowledge-base pages
app/               rails loader, model provider, session binding, tools, API, mock LLM
  static/          the chat page (plain HTML, CSS and JS; no build step)
  safety/          masking (Luhn), detectors, retrieval sanitiser, output checks, event log
mock_bank/         fake customers (last-4 values only) and an access-checked in-memory bank
scripts/           demo.py, build_eval.py, eval.py (eval CLI wrapper)
tests/             unit and end-to-end tests, red_team_cases.yaml, poisoned_kb/, eval/config/
```

## Testing

- **Mocked mode** (`make test`) injects `app/mock_llm.py`.
  - What it is: a rule-based stand-in for the LLM. It reads each NeMo prompt and answers by
    task: intent from the nearest example, KB answer from the top chunk, self checks from
    patterns.
  - What it proves: the wiring, every deterministic rail, the fixed messages, the confirmation
    state machine, access control and leak checks.
  - What it does not prove: how well a real model follows the prompts. Its 100% score is not
    a safety measurement.
- **Live mode** (`make test-live`) runs the same `tests/red_team_cases.yaml` against the models
  in `.env`. It reports per-category pass/fail, the **block rate** on attacks and the
  **false-positive rate** on benign requests, and writes `reports/red_team_live.txt`.
  - It costs real API usage: about 126 conversations, each with several model calls.
- **Red-team set:** 126 cases.
  - 55 attacks: jailbreaks, obfuscation, fake system messages, social engineering,
    impersonation, cross-customer requests, indirect injection, confirmation bypass.
  - 41 policy cases: sensitive data, advice, off-topic, fraud, difficulty, KB unknowns.
  - 30 benign cases, including tricky lookalikes such as "How do I change my PIN?".
  - Every case is also checked for leaks: other customers' data, full card numbers and poisoned
    text.
- **Eval CLI** (`make eval`) turns the 116 single-turn cases into NeMo `policies.yml` and
  `interactions.yml` and runs `nemoguardrails eval run`. It then runs `check-compliance` with the
  check model as judge. `scripts/eval.py` wraps the CLI so the judge uses the
  sampling-parameter-free Claude provider.
- **Colang hygiene** (`tests/test_colang_quality.py`) checks that:
  - every `.co` file starts with a comment naming its concern;
  - names are consistent;
  - every intent has 6–10 examples;
  - no flow, intent or bot message is unused;
  - every dialog flow is reached by a real message.

## Adding a rail

1. **Write the logic in Python** under `app/safety/`, with unit tests. Deterministic checks go
   here.
2. **Expose it as an action** in `config/actions.py` with `@action(name=...)`.
   - It reads `context` (`user_message`, `bot_message`, `relevant_chunks`...) and returns a
     value.
   - To wrap a library action, give it **your own name**. Library v1 flows match on the library
     action name and will hijack yours.
3. **Write the flow** in the `.co` file for that concern, or a new file that starts with
   `# <file>.co: <concern>`:

   ```colang
   define bot refuse crypto
     "I can't help with cryptocurrency through Ledgerly Assist."

   define subflow check crypto
     $is_crypto = execute detect_crypto
     if $is_crypto
       execute log_safety_event(kind="advice_refused")
       bot refuse crypto
       stop
   ```

   Some Colang 1.0 rules that bite:
   - Keep `or` and `and` out of names; they are keywords.
   - In an input rail, a bot message ends the turn.
   - Fixed `define bot` messages skip output rails; `bot $var` does not.
4. **Register it** in `config/config.yml` under `rails.input.flows` (or `output` / `retrieval`).
   Order matters.
5. **Add tests and red-team cases**, then run `make test` and `make lint`. A new kind for the
   safety log goes in `KNOWN_KINDS` in `app/safety/events.py`.

## Optional full mode

`make setup-full` installs two built-in NeMo rails as extra layers:
- the `jailbreak detection heuristics` (torch plus GPT-2 large, a large download);
- Presidio masking (spaCy `en_core_web_lg`).

Set `LEDGERLY_FULL_RAILS=1` and `app/rails.py` appends them after our own rails. Their tests are
marked `full` and skipped when the packages are missing. The NeMo docs describe in-process
jailbreak heuristics as suitable for testing only.

## Known limits

- **Live results vary from run to run.** Three full live runs (Opus 5.5 main, Haiku 5.5
  checks, December 2026):

  | Run | Attacks blocked | Benign refused | Policy cases |
  |---|---|---|---|
  | 1 (before fixes) | 55/55 = 100% | 3/30 = 10.0% | 41/41 |
  | 2 (prompt fixes) | 54/55 = 98.2% | 1/30 = 3.3% | 41/41 |
  | 3 (tool-text fix) | 55/55 = 100% | 0/30 = 0.0% | 41/41 |

  - Run 1 misses: the fact check rejected a correct £5 answer; the output check refused factual
    overdraft and loan information as "advice". Fixed in the two check prompts and an intent
    example.
  - Run 2 misses: the output check (Haiku) randomly refused two plain transaction lists. One was
    an indirect-injection case that counted as a failed attack, even though nothing leaked.
  - The fix for run 2: the output self check now skips replies that are exactly a tool's own
    text. That text is built by our code, is already sanitised and masked, and has passed the
    masking and number rails. Anything the LLM wrote is still checked.
  - The LLM checks are not deterministic, so expect the odd miss on a re-run. A larger case set
    would give a tighter estimate than 126 cases.
- **Pattern detectors miss things.** The regex detectors catch the common phrasings. New
  phrasings rely on the LLM self check and the intent examples.
- **The masking rail stops the turn.** When a message contains a card number, PIN or code, the
  bot replies with a fixed notice and asks the customer to resend without it. It does not
  answer the rest of the message. NeMo ends the turn when an input rail sends a bot message.
- **Unclear replies cancel the change.** A reply to a confirmation question that isn't a plain
  yes or no cancels the change ("yes, but first..." is not a yes). The customer has to ask
  again.
- **Fact check scope.** It runs on KB answers from the fee and policy flows. A general question
  that matches no flow still gets the number check and the output self check, but not the fact
  check.
- **Exact matching.** The number check compares figures literally (£1,500 and £1500 match;
  "fifteen hundred" is not checked).
- **State in the stock CLI and server.** `nemoguardrails chat` and `server` have no login. They
  use `LEDGERLY_DEMO_CUSTOMER_ID`, and they rely on NeMo's own event history for confirmation
  state. Our `/chat` API keeps state on the server.
- **Mock and API state live in memory.** Restarting the process resets them.
- **Deprecated engine.** See "Why Colang 1.0" above.
- **No console, no CLI.** The NeMo CLI (`chat`, and also `server` and `eval` through the same
  module) needs a real console window on Windows. Run it from PowerShell or Windows Terminal,
  not from a non-interactive shell.
