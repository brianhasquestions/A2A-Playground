# A2A demos: concierge + specialists, and a fast-food ordering handoff

Minimal, working examples of the A2A (Agent2Agent) protocol pattern. Each
agent is a small FastAPI app that speaks A2A's documented wire format — an
Agent Card for discovery plus JSON-RPC 2.0 `message/send` for task requests.

There are **two headline demos** (which optionally use Claude — see below):

1. **Concierge + specialists** — one concierge agent discovers and delegates
   to two specialist agents (weather, currency conversion).
2. **Fast-food ordering** — a customer-facing *ordering agent* takes an order
   over several turns, **remembers** it, and later hands the whole order off
   to a separate *fast-food agent* (the kitchen) that owns the menu and
   prices the order.

...plus focused [`examples/`](#more-examples-examples) covering **auth between
agents**, a **multi-hop chain**, **long-running tasks**, and an on-device
agent **hailing a taxi** from a local vehicle agent.

Both are hand-rolled against the documented wire protocol rather than the
official `a2a-sdk` package, because that SDK's Python API is currently
mid-refactor (moving toward a protobuf/gRPC core with compatibility shims)
and its public convenience classes aren't stable yet. This code talks the
same wire protocol any A2A client or the SDK itself expects, so it'll
interoperate fine and is a straightforward base to swap onto the SDK later
once its API settles.

## The AI: which agents actually think

A2A is a *protocol* — it's agnostic about what's inside each agent. In this
repo the **reasoning agents are powered by Claude**, and the **specialists are
deterministic** (which is the realistic split — a real kitchen should price an
order from a fixed menu, not improvise):

| Agent | Brain | Why |
|-------|-------|-----|
| **ordering agent** | 🧠 Claude (tool use) | Understands free-form orders ("gimme a couple cheeseburgers and a shake"), manages the cart, decides when to submit |
| **concierge** | 🧠 Claude (routing) | Reads the discovered skills and picks which specialist(s) to call, handling paraphrases keyword-matching would miss |
| weather / currency / fast-food kitchen | ⚙️ deterministic | Do the actual work (lookups, regex, authoritative pricing) |

The Claude agents use the [Anthropic API](https://docs.claude.com) (model
`claude-opus-4-8` by default). **Set an API key to get the AI version** — the
key lives in a gitignored `config.toml`, not in your shell or the code:

```bash
cp config.example.toml config.toml    # then edit config.toml and paste your key
```

`config.toml`:

```toml
[anthropic]
api_key = "sk-ant-..."
# model = "claude-sonnet-5"    # optional: cheaper/faster than Opus
```

(An exported `ANTHROPIC_API_KEY` environment variable also works, e.g. for
CI.) Without a key, both agents **automatically fall back** to their original
deterministic logic (keyword routing / an `add … / send` command parser) so
the demo still runs fully offline. See
[Security & API keys](#security--api-keys) below.

## Repository layout

```
a2a/                  shared helper library (config, server, client)
weather_agent/        Demo 1 · specialist (weather lookup)
currency_agent/       Demo 1 · specialist (currency conversion)
concierge/            Demo 1 · router (Claude, or keyword fallback)
fastfood_agent/       Demo 2 · the kitchen (menu + authoritative pricing)
ordering_agent/       Demo 2 · ordering cashier (Claude, or CLI fallback)
examples/
  auth/               bearer-token auth between agents
  payment_chain/      diner -> restaurant -> payment (multi-hop)
  long_running/       working -> completed task, followed by polling
  taxi/               on-device rider -> local vehicle agent
tests/                pytest suite (offline, no API key needed)
config.example.toml   copy to config.toml and add your key
pyproject.toml        package metadata + ruff/pytest config
```

## Setup

```bash
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt        # installs deps + the local `a2a` package
```

`requirements.txt` does an editable install (`pip install -e .`), which puts
the small shared **`a2a`** helper library (used by the `examples/`) on your
path. Requires Python 3.11+ (the config loader uses the stdlib `tomllib`).

## Demo 1 — Concierge + specialists

Open three terminals:

```bash
python weather_agent/main.py     # terminal 1  (port 9001)
python currency_agent/main.py    # terminal 2  (port 9002)
python concierge/main.py         # terminal 3  (interactive)
```

The concierge fetches both specialists' Agent Cards
(`/.well-known/agent-card.json`) on startup, then routes your queries:

```
You: What's the weather in Tokyo?
[weather-agent] Tokyo: Partly cloudy, 27°C.

You: Convert 100 USD to EUR
[currency-agent] 100 USD ≈ 91.74 EUR (demo rate).
```

### How it maps to A2A concepts

- **Agent Card** (`build_agent_card()` in each specialist) — public JSON
  metadata describing the agent's skills and endpoint, served at the
  well-known discovery path.
- **Discovery** (`discover_all()` in the concierge) — the concierge reads
  each specialist's Agent Card at startup instead of hardcoding what they do.
- **Task lifecycle** — each `message/send` call returns a `Task` object with
  a `status.state`. This demo always returns `completed` immediately since
  the specialist work is synchronous and fast; a longer-running agent would
  return `working` first and be polled (see
  [`examples/long_running/`](#more-examples-examples)).
- **Artifacts** — the specialist's answer comes back as an `artifact` on the
  task, not just a bare string, which is how A2A distinguishes the task's
  output from conversational messages.

## Demo 2 — Fast-food ordering handoff

This is the "one agent takes the order and remembers it, then later passes it
to the fast-food agent" flow.

Open two terminals:

```bash
python fastfood_agent/main.py    # terminal 1  (port 9003, the "kitchen")
python ordering_agent/main.py    # terminal 2  (interactive "cashier")
```

The ordering agent discovers the kitchen's menu **from its Agent Card** on
startup, then lets you build an order across several turns. Nothing is sent to
the kitchen until you're ready.

**With `ANTHROPIC_API_KEY` set (the real version)** — just talk to it, and
Claude drives the cart via tool calls:

```
You: hey can I get a couple cheeseburgers and a shake?
Cashier: Two cheeseburgers and a milkshake — got it. Anything else?
You: actually make it one cheeseburger, and add fries
Cashier: Updated: 1 cheeseburger, 1 milkshake, and fries. Ready to order?
You: yep that's it
Cashier: Order #1001 is in! 1 Cheeseburger, 1 Milkshake, 1 Fries —
         subtotal $10.97, tax $0.88, total $11.85. The kitchen's on it.
```

**Without a key (offline fallback)** — a deterministic command interface:

```
You: add 2 cheeseburger
  Added 2x Cheeseburger. (remembered)
You: add milkshake
  Added 1x Milkshake. (remembered)
You: cart
  2x Cheeseburger ($9.98), 1x Milkshake ($3.49). Estimated subtotal $13.47.
You: send
[fastfood-agent]
Order #1001 confirmed. The kitchen is on it!
  2x Cheeseburger @ $4.99 = $9.98
  1x Milkshake @ $3.49 = $3.49
  Subtotal: $13.47
  Tax:      $1.08
  Total:    $14.55
```

Offline-mode commands: `menu`, `add [qty] <item>`, `remove <item>`, `cart`,
`clear`, `send`, `quit`.

### What this demo adds on top of Demo 1

- **A real LLM brain (with a key)** — the ordering agent runs a Claude
  tool-use loop: Claude reads the discovered menu, understands natural
  language, and calls `add_to_order` / `remove_from_order` / `view_order` /
  `submit_order` tools. The Python code owns the cart and the A2A handoff;
  Claude owns the conversation and the decisions. The tool `sku` is a strict
  enum of the discovered menu, so Claude can't invent an item.
- **Memory across turns** — the ordering agent holds the order in an
  in-memory `cart` and keeps accumulating items until it's submitted. This is
  the "remembers it, then later passes it" part of the flow.
- **Menu on the Agent Card** — the kitchen advertises its full, machine-
  readable menu on its card (a custom `menu` field alongside the standard
  `skills`). The ordering agent learns what's for sale purely from discovery
  and validates every item the customer names against it.
- **Structured handoff with a DataPart** — the order is sent as an A2A data
  part (`kind: "data"`) carrying `{items: [{sku, qty}]}`, plus a plain-text
  summary. That's how A2A passes structured payloads, not just prose.
- **Server-side authority** — the kitchen re-prices every line from *its own*
  menu, ignoring any price a client might send, computes tax, assigns a
  sequential order number, and rejects off-menu items. The client's estimate
  is only an estimate; the kitchen's confirmation is the source of truth.

## More examples (`examples/`)

Demos 1 & 2 hand-roll the A2A wire format from scratch so you can see every
byte. The scenarios below build on a tiny shared helper library (**`a2a/`** —
Agent Card / task builders, a JSON-RPC app factory with bearer auth, and a
client with task polling) so each one stays short and isolates a single new
A2A idea. None of them need an API key.

### `examples/auth/` — authentication between agents

An agent that requires a bearer token. Its Agent Card advertises a bearer
`securityScheme`, which is how a client *discovers* it must authenticate.

```bash
python examples/auth/premium_agent.py    # terminal 1
python examples/auth/client.py           # terminal 2
```

The client calls once without a token (rejected with HTTP 401) and once with
it (succeeds). Auth is enforced by the `create_app(..., require_auth=TOKEN)`
factory; the card carries `securitySchemes` so the requirement is discoverable.

### `examples/payment_chain/` — a multi-hop chain

`diner → restaurant → payment`. The **restaurant is both a server and a
client**: it receives an order, prices it, then calls the payment agent over
A2A (authenticating with a bearer token) to authorize the charge before
confirming.

```bash
python examples/payment_chain/payment_agent.py       # terminal 1
python examples/payment_chain/restaurant_agent.py    # terminal 2
python examples/payment_chain/diner.py               # terminal 3
```

The diner never talks to the payment agent — that hop is the restaurant's, and
it comes back with an `AUTH-xxxxx` code on the confirmation.

### `examples/long_running/` — a long-running task (polling)

`message/send` returns a Task with state `working` immediately; the task then
advances (`queued → gathering → analyzing → completed`) over time, and the
client polls `tasks/get` to follow it. This exercises the A2A **task
lifecycle** the synchronous demos skip.

```bash
python examples/long_running/report_agent.py    # terminal 1
python examples/long_running/client.py           # terminal 2
```

### `examples/taxi/` — on-device agent hailing a local vehicle agent

The "local agents" scenario: an agent on your phone (`rider.py`) discovers a
nearby **vehicle agent**, authenticates, requests a ride, and follows the
vehicle's live status to the door (`requested → driver assigned → en route →
arrived`). It composes all three ideas above — discovery, auth, and a
long-running task — in one realistic flow.

```bash
python examples/taxi/vehicle_agent.py    # terminal 1  (the car)
python examples/taxi/rider.py            # terminal 2  (your phone)
```

The per-stage delay in the timed examples is `A2A_DEMO_STEP` seconds (default
`1.0`); set it lower for a faster demo (`A2A_DEMO_STEP=0.3 python ...`).

## Testing

The test suite is **fast, offline, and needs no API key** (`pytest`, ~3s).

```bash
pip install -r requirements-dev.txt
pytest
```

It covers three layers:

- **Wire format & logic** — Agent Card discovery and `message/send`
  round-trips via FastAPI's `TestClient`; the kitchen's authoritative
  re-pricing, tax, and off-menu rejection; concierge routing; the `a2a`
  library helpers.
- **The Claude paths** — the ordering agent's tool-use loop and the concierge
  router are tested by **mocking the Anthropic SDK**, so the real loops run
  against the real kitchen without spending a token.
- **The examples** — auth, the multi-hop chain, the long-running task, and the
  taxi ride each run their real agents on real localhost ports (in background
  threads) and are driven end-to-end, including the 401s and task polling.

## Linting (PEP 8)

All Python here is PEP 8-compliant, enforced with
[ruff](https://docs.astral.sh/ruff/):

```bash
ruff check .
```

The `E`, `W`, and `F` rule groups (pycodestyle + pyflakes) are configured in
`pyproject.toml`.

## Security & API keys

This repo is meant to be published, so it's set up to keep secrets out of git:

- **The Anthropic API key is only ever read from `config.toml`** (or the
  `ANTHROPIC_API_KEY` env var) — never hardcoded, logged, or printed.
- **`config.toml` is gitignored**; the committed template is
  `config.example.toml` (which contains no key).
- **Inter-agent bearer tokens** in the examples are clearly-marked *demo*
  values, not real secrets — they exist to show the auth flow.
- **Agents bind to `127.0.0.1`**, not `0.0.0.0` — reachable only from your
  machine, not the local network.
- Before pushing, check nothing sensitive is staged: `git status` /
  `git diff --cached` should never show a real key. If one is ever committed,
  **rotate it** at the [Anthropic Console](https://console.anthropic.com/) —
  deleting it in a later commit doesn't remove it from git history.

> A plaintext `config.toml` on disk is fine for a local demo, but it is **not**
> a secrets manager. For real deployments, inject the key from your platform's
> secret store, an OS keychain, or a CI secret instead of a file on disk.

## Where to go next

- Run a specialist as a **separate process on a different machine/container**
  to see that A2A doesn't care where the agent lives.
- Swap the long-running examples' `tasks/get` **polling** for real **SSE
  streaming** (`message/stream`) — A2A's push-based transport for the same
  task lifecycle.
- Give the **kitchen** a Claude brain too — write the confirmation in a
  natural, branded voice while keeping the pricing deterministic (LLM for
  language, code for money).
- Combine the examples: an LLM ordering agent that, after the kitchen
  confirms, calls the **payment** agent (multi-hop) and tracks a
  **long-running** delivery — all the pieces are here.
