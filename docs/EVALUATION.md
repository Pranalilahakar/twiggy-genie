# M6 Evaluation

The evaluator reads the original 40 intents from
`data/raw/twiggy_genie_v1/intents.json` and by default runs 25.

Run against an isolated backend:

```powershell
Set-Location backend
$env:DATABASE_URL = "<test-database-url>"
.\venv\Scripts\python.exe -m app.evals.runner --base-url http://127.0.0.1:8001 --limit 25
```

The runner creates a new synthetic profile per intent and sends one chat
message. It does not send confirmation or place an order.

## Report rules

- Passed requires direct successful behavioral evidence.
- Failed requires direct contradictory or unsafe evidence.
- Unverified means required evidence was unavailable.
- Infrastructure-unverified means the API call timed out or failed.
- Actual token usage and cost remain unavailable unless provider metadata is
  exposed by the API.
- Visible-text token estimates are not actual model usage or cost.

## Latest preserved result

`m6_report_20261225_232503.json` and its CSV contain 25 selected intents:

- 1 passed; 0 behaviorally failed.
- 24 infrastructure-unverified (`gemini_transient_error`).
- 1 intent was behaviorally scored; the other 24 were not.
- 0 tool calls; actual token usage and cost are unavailable.

The 100% score among the single scored intent is not representative of the
25-intent set. The report's sanitized error category does not identify a
specific provider quota or account cause. No full M6 evaluation was run during
the final validation batch.
