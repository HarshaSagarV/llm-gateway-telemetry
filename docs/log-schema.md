# Log schema

The gateway writes one event for every request it receives, including ones it refuses or
that fail. Each event is a small Parquet file in `data/events/` (set with `EVENT_DIR`).
DuckDB reads them all as one table:

```sql
SELECT status, count(*) FROM 'data/events/*.parquet' GROUP BY status;
```

| Column | Type | Meaning |
|---|---|---|
| `request_id` | text | The caller's `X-Request-ID` if it is up to 64 letters, digits, `-` or `_`; otherwise made by the gateway |
| `time` | timestamp | When the request finished, in UTC |
| `session_id` | text | The caller's `X-Session-ID`, or empty |
| `key_hash` | text | Keyed fingerprint of the API key that was sent. The same key always gives the same value; the key cannot be read back from it |
| `model` | text | The model the request asked for |
| `prompt` | text | The messages sent, with secrets replaced by placeholders such as `[EMAIL_1]`. Empty for unknown keys |
| `response` | text | The model's answer, cleaned the same way. Empty if there was none |
| `prompt_hash` | text | Keyed fingerprint of the original prompt, so repeated prompts can be matched |
| `response_hash` | text | Keyed fingerprint of the original answer, or empty |
| `masked_count` | integer | How many places were replaced in the prompt and the answer |
| `tool_calls` | text | Names of tools the model asked to call, separated by commas |
| `tokens_in` | integer | Tokens in the prompt, from the model. Empty if there was no answer |
| `tokens_out` | integer | Tokens in the answer. Empty if there was no answer |
| `cost_usd` | decimal | Estimated cost in US dollars: tokens in and out times the rates in `prices.json` (dollars per million tokens, with `*` for any model not listed). Empty if there are no token counts or no rate. An estimate, not a bill |
| `latency_ms` | integer | Time taken, in milliseconds |
| `status` | integer | What the caller received: 200 answered, 400 streaming refused, 401 unknown key, 429 too many requests, 502 model did not answer |

## Rules

- **Fingerprints** use a secret kept in `data/key_secret.txt`. Without it they cannot be
  recreated.
- **Text** is kept only for callers whose key was accepted, and only the first 50,000
  characters of the prompt and of the answer.
- **If the log cannot be written,** nothing is forwarded to the model (503). If an event
  cannot be saved after the model answered, the caller gets an error (500) and no answer.
- Treat the files as sensitive. Redaction can miss things.
