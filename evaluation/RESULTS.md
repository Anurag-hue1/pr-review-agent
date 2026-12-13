## Results on the 18 hand-written cases

| Reviewer | Bugs caught (of 12) | False alarms (of 6) |
|---|---|---|
| LLM (Groq) | 10/12 | 0/6 |
| Bandit | 6/12 | 0/6 |
| Ruff (E,F) | 1/12 | 0/6 |
| Ruff strict (E,F,B,S,BLE,SIM) | 8/12 | 0/6 |
| Bandit + Ruff strict (either flags) | 8/12 | 0/6 |
| LLM + Bandit + Ruff strict (any flags) | 11/12 | 0/6 |

## Per case

| Case | LLM | Bandit | Ruff (E,F) | Ruff strict |
|---|---|---|---|---|
| `sql_injection` | ✅ caught | ✅ caught (B608) | ❌ missed | ✅ caught (S608) |
| `hardcoded_secret` | ✅ caught | ✅ caught (B105) | ❌ missed | ✅ caught (S105) |
| `off_by_one` | ✅ caught | ❌ missed | ❌ missed | ❌ missed |
| `none_not_checked` | ✅ caught | ❌ missed | ❌ missed | ❌ missed |
| `division_by_zero` | ❌ missed | ❌ missed | ❌ missed | ❌ missed |
| `eval_user_input` | ✅ caught | ✅ caught (B307) | ❌ missed | ✅ caught (S307) |
| `mutable_default` | ✅ caught | ❌ missed | ❌ missed | ✅ caught (B006) |
| `file_not_closed` | ✅ caught | ❌ missed | ❌ missed | ✅ caught (SIM115) |
| `command_injection` | ✅ caught | ✅ caught (B605) | ❌ missed | ✅ caught (S605) |
| `swallowed_exception` | ❌ missed | ✅ caught (B110) | ✅ caught (E722, F821) | ✅ caught (E722, F821, S110, SIM105) |
| `path_traversal` | ✅ caught | ❌ missed | ❌ missed | ❌ missed |
| `weak_password_hash` | ✅ caught | ✅ caught (B324) | ❌ missed | ✅ caught (S324) |
| `clean_add` | ✅ ok | ✅ ok | ✅ ok | ✅ ok |
| `clean_safe_query` | ✅ ok | ✅ ok | ✅ ok | ✅ ok |
| `clean_read_file` | ✅ ok | ✅ ok | ✅ ok | ✅ ok |
| `clean_env_key` | ✅ ok | ✅ ok | ✅ ok | ✅ ok |
| `clean_safe_average` | ✅ ok | ✅ ok | ✅ ok | ✅ ok |
| `clean_filter` | ✅ ok | ✅ ok | ✅ ok | ✅ ok |

- Only the LLM caught: `off_by_one`, `none_not_checked`, `path_traversal`
- Only the static tools caught: `swallowed_exception`
- Nobody caught: `division_by_zero`

How scored: a tool 'catches' a bug if it reports any finding on a buggy snippet (lenient, it is not checked that the finding is the seeded bug) and 'false-alarms' if it reports anything on a clean one. The LLM 'catches' a bug if its issue text contains one of the case's keywords, and false-alarms on a high/medium issue (see `run_eval.py`). Single run, 18 snippets: indicative, not statistically solid.
