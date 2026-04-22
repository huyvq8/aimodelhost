# AI Virtual Host Platform (Demo-Operable Runtime)

## Run

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export VIRTUAL_HOST_DB_PATH=data/virtual_host.db
uvicorn app.main:app --reload
```

## Runtime Guardrail Rules

Runtime flow is policy-first and deterministic:
1. event enters priority engine
2. policy decision object is produced
3. LLM formats text only (no behavior authority)
4. post-LLM guardrails enforce output constraints
5. action/trace is logged

Post-LLM guardrails enforce:
- hard length cap (`max_length`)
- no multi-paragraph output (`\n` flattened)
- no behavior outside policy decision
- sanitize + emotion/action consistency checks before final action

## Fairness / Starvation Handling

Priority rules:
- `vip_gift > gift > chat > idle/system`
- repeated low-value chat spam can be throttled/dropped
- chat fairness boost is applied after high-priority gift bursts to prevent starvation

Priority/fairness reasons are written into decision traces.

## Personality + Idle Continuity

Host behavior differences are config-driven:
- `response_probability`
- `emotion_intensity`
- `gift_bias`
- `verbosity_cap`
- `idle_frequency`

Idle engine behavior:
- only emits idle lines when meaningful events are absent
- context-aware idle templates (`chat`/`gift`/`default` continuity)
- cooldown + anti-repeat window

## Operator-Visible Runtime Fields

Admin UI now surfaces the latest runtime audit fields:
- latest policy decision
- latest priority reason
- latest final action
- current appearance version + source marker
- session_start_contract readiness summary

Trace APIs:
- `GET /logs`
- `GET /runtime/decision-traces`

## End-to-End Demo Flow (No Browser Tooling Required)

1. Start server and open `/admin`
2. Start `linh` session
3. Send one chat event
4. Send one gift event
5. Refresh trace inspector and verify policy/priority/final_action fields
6. Repeat with `my` and compare deterministic personality differences
7. Stop session

Or run scripted smoke path:
```bash
python scripts/smoke_e2e.py
```

## Tests

`tests/test_appearance_foundation.py` covers:
- post-LLM enforcement
- chat fairness under gift bursts (anti-starvation)
- spam throttle behavior
- personality config differences (Linh vs My)
- idle continuity anti-repeat behavior
- decision trace completeness
- policy authority vs LLM behavior authority


## RUN DEMO (Final Runbook)

Install + run:
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m app.main
```

Trigger demo flow (new terminal):
```bash
# 1) start session
curl -s -X POST localhost:8000/sessions/start -H "content-type: application/json" -d "{\"host_id\":\"linh\"}"

# 2) send chat
curl -s -X POST localhost:8000/events/send -H "content-type: application/json" -d "{\"session_id\":\"<SESSION_ID>\",\"event\":{\"type\":\"chat\",\"priority\":3,\"payload\":{\"user_name\":\"demo_user\",\"message\":\"xin chao\"}}}"

# 3) send gift
curl -s -X POST localhost:8000/events/send -H "content-type: application/json" -d "{\"session_id\":\"<SESSION_ID>\",\"event\":{\"type\":\"gift\",\"priority\":5,\"payload\":{\"user_name\":\"demo_user\",\"gift_type\":\"Rose\",\"vip_gift\":true}}}"

# 4) inspect status + traces
curl -s localhost:8000/runtime/status
curl -s localhost:8000/runtime/decision-traces?limit=10

# 5) stop session
curl -s -X POST localhost:8000/sessions/stop -H "content-type: application/json" -d "{\"session_id\":\"<SESSION_ID>\"}"
```

Expected evidence outputs:
- `/runtime/status` shows `session_active`, `current_host`, `last_event_time`, `last_action_type`
- traces include verdicts such as `RESPONDED_CHAT`, `RESPONDED_GIFT`, `IDLE_TRIGGERED`, `DROPPED_SPAM`
- session start includes `session_start_contract` trace entry

## Constrained Environment Evidence Run (No FastAPI/Pydantic install required)

When package installation is blocked, run the built-in runtime harness:

```bash
python scripts/run_e2e_evidence.py
```

This executes the existing `HostRuntime` loop directly and produces:
- `session_start_contract`
- chat -> response
- gift -> response
- idle timeout trigger
- runtime status snapshot (`GET /runtime/status` equivalent)
- structured decision traces with `event`, `decision`, `llm_text`, `final_action`, `verdict`

Artifact output:
- `artifacts/e2e_evidence.json`
- `artifacts/runtime_status.sample.json`
- `artifacts/decision_traces.sample.json`
- `artifacts/e2e_execution.log`

## Pydantic Stub Discipline (Constrained vs Real Runtime)

- `app/models.py` always attempts real `pydantic` first.
- `app/pydantic_stub.py` is only a constrained-environment fallback when `pydantic` import fails.
- For production/runtime parity, install real dependencies from `requirements.txt` and run with real `pydantic` + real `fastapi/uvicorn`.
- The stub path is allowed only for local/demo evidence runs where package install is blocked.

## API Evidence Runbook (Real Server/API Surface)

Install (preferred real runtime):
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Start app server:
```bash
python -m app.main
```

API demo:
```bash
curl -s localhost:8000/hosts
curl -s -X POST localhost:8000/sessions/start -H 'content-type: application/json' -d '{"host_id":"linh"}'
curl -s -X POST localhost:8000/events/send -H 'content-type: application/json' -d '{"session_id":"<SESSION_ID>","event":{"type":"chat","priority":3,"payload":{"user_name":"api_user","message":"hello via api"}}}'
curl -s -X POST localhost:8000/events/send -H 'content-type: application/json' -d '{"session_id":"<SESSION_ID>","event":{"type":"gift","priority":4,"payload":{"user_name":"api_user","gift_type":"Rose","value":50}}}'
curl -s localhost:8000/runtime/status
curl -s 'localhost:8000/runtime/decision-traces?limit=20'
curl -s -X POST localhost:8000/sessions/stop -H 'content-type: application/json' -d '{"session_id":"<SESSION_ID>"}'
```

Expected outputs:
- `/hosts` contains seeded hosts (`linh`, `my`).
- `/sessions/start` returns a `session_id`.
- Event send APIs return `{"queued": true}`.
- `/runtime/status` returns activity fields (`session_active`, `current_host`, `last_event_time`, `last_action_type`).
- `/runtime/decision-traces` includes chat/gift responses and policy verdicts.
