# Architecture

Scout is a **workflow with a few model calls inside it**, not one autonomous agent. The steps
are known in advance, so plain Python runs them in order and calls a model only where judgment
is needed. Only one step (finding a contact) is a small tool-using agent, capped at 5 calls.
That keeps it cheap, testable and predictable.

```
            +-------------------- scout/pipeline.py: run() --------------------+
 watchlist  |  collect -> filter -> score -> pick -> contact -> draft -> critic |--> Telegram card
 HN, /add   |  sources/   filters   steps     steps    steps     steps   steps |      |
            +-------------------------------+-----------------------------------+      v
                                            |                                   you edit + send
                     store.py (SQLite)  <---+--->  llm.py (gateway, meter)          |
                                                                                    v
                         handle_action() <---- button taps: sent / replied / ... ---+
                         run_followups()  ---> day-5 follow-up card
                         weekly_report()  ---> reply rate, precision, cost, gaps
```

## Design decisions (and why)

| Decision | Why | Trade-off |
| --- | --- | --- |
| Workflow, not a free-roaming agent | Steps are known; cheaper, debuggable, testable | Less "magic"; new behaviour needs code |
| One LLM gateway (`llm.py`) | One place for models, cost meter, budget cap, test fake | A thin layer to maintain |
| Forced tool use for JSON | The API returns a dict matching a schema; Pydantic validates | Schema must be kept in sync with models |
| Retry once on invalid output | Most format slips fix themselves with the error shown | Costs one extra call when it happens |
| Pure `parse()` + thin `fetch()` per source | Parsers are tested on fixtures, no network in tests | Fixtures can drift from live APIs: re-save them |
| SQLite, plain SQL | Zero setup, one-file backup, every query readable | Single writer; fine for one user |
| Events table, not status columns | Any metric can be recomputed later | Slightly more SQL in reports |
| Telegram polling (`getUpdates`) | No server or webhook; a daily job picks up yesterday's taps | Taps are handled at the next run or while `scout bot` runs |
| Critic = rules + small model | Rules catch length/phrases/ids for free; model catches "generic" and invented claims | Model critic adds a small cost |
| Untrusted text wrapping, tool-less drafter | Limits prompt injection from job posts | Wrapping is a mitigation, not a guarantee |

## Data flow per pick

`Job` -> `Score` (fit, why, missing, evidence ids) -> pick row -> `Contact` -> `Draft` ->
`CriticResult` -> card -> events (`shown`, `sent`, `followup_due`, `replied` ...).

## Tables

`jobs`, `scores`, `picks`, `contacts`, `drafts`, `events`, `examples`, `deliveries`
(Telegram message -> pick), `runs` (cost and errors per run), `kv` (Telegram offset).
See `scout/store.py` for the schema.

## Where to extend

- New job board: add `scout/sources/<name>.py` with `parse()` + `fetch()`, a fixture and a
  test, and register it in `ADAPTERS`.
- New model provider: add a class with `json()` (and optionally `agent()`) to `llm.py`.
- New step: write the prompt in `scout/prompts/`, the schema and function in `steps.py`, call
  it from `pipeline.py`, and add a fake responder in `llm.DEFAULTS`.
