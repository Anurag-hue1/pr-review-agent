# PR Review Agent

A GitHub Action that reviews every pull request with an LLM (Groq) and posts
the findings as a PR comment: bugs, security issues, missing error handling.

![Bot review](docs/bot-review.png)

## Setup
1. Copy `.github/workflows/review.yml` and `reviewer/review.py` into your repo.
2. Add a repository secret named `GROQ_API_KEY` (Settings > Secrets and variables > Actions).
3. Open a pull request. The bot comments within about a minute.

## Limitations
- Diffs longer than 24,000 characters are truncated.
- It correctly flagged a hardcoded secret and an SQL injection in a test PR, but it also
  raised a false alarm on code that was fine. Treat results as suggestions, not proof.
- Model availability on the provider changes over time, so the model name is set in one
  place (`MODEL`) and may need updating.

  ## Evaluation
Tested on 18 hand-written code snippets (12 with one hidden bug each, 6 correct):
- Caught 10 of 12 hidden bugs
- 0 false alarms on the 6 correct snippets

Note: small test set, results can vary slightly between runs.