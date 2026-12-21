Implement $ARGUMENTS from @TICKETS.md, following @CLAUDE.md (especially Simplicity rules)
and the relevant sections of @docs/ARCHITECTURE.md.

1. Plan: list files, functions (one line each), and test names. Estimate total lines. Stop and wait.
2. After approval: write the tests first, run them, show they fail.
3. Implement the minimum to pass. Run `make test`.
4. Self-review the diff against the Simplicity rules; remove anything unneeded.
5. Append 2–4 lines to docs/DECISIONS.md. Summarise what was deferred.