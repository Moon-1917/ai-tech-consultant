# Codex development log

These five excerpts come from the actual Codex conversation. The full threads provide review context.

| Prompt excerpt | How it changed the work |
|---|---|
| “Write deterministic tests with mocked API responses.” | Replaced provider transports during tests. Kept the HTTP services, validation and databases real. |
| “Preserve Claude integration as an optional provider because the assignment requires it.” | Kept the Claude tool workflow and added an explicit Gemini development profile. The assignment still requires Claude. |
| “Preserve all existing uncommitted changes.” | Compared the checkout with GitHub and verified the pushed commits against remote main. |
| “Identify the actual provider error rather than guessing.” | Traced the meeting failure through the gateway. Separated the observed HTTP 400 from a possible schema limit. |
| “Keep verification offline and use non-generation checks only” | Ran the saved meeting on an isolated copy with mocked responses. Checked the original rows afterward. |

## A rejected answer and its correction

The earlier Codex-generated adapter returned “Gemini request failed (provider HTTP 400). Check the model, API key and request configuration.” The applicant reported that answer and requested a specific diagnosis. The message discarded the provider detail and suggested checking credentials without evidence of an authentication failure. Two previous stages had already succeeded.

The correction in commit `faf53da` classifies the error, retains the model, task and safe field names, and excludes raw provider text. Regression tests cover a schema rejection, a credential error and retrying the saved record. New failed attempts also retain the last reported processing stage. The old response body cannot be recovered. No live retry was used to claim a successful fix.

## Offline verification

The operator approved one local vision model and five public screenshots. SmolVLM supplied short captions. Windows OCR read individual labels and misread a 30-day interval as 50 days. The reviewed index excludes that value. The dashboard identifies offline evidence explicitly. No paid generation or live provider comparison was performed.

The later scope-validation incident was separate from the HTTP 400. The older adapter recorded an invalid result without a field path. The exact original mismatch is unknown. Mocked cases now check equivalent spellings, strict nested validation, missing fields, ID conflicts and incomplete responses. An offline replay on a disposable database completed all six stages. A separate synthetic follow-up exercise checked new work, estimates, quotation and approval. Neither check measured Gemini or Claude.

The operator requested a delete option for meetings, emails and expert answers. To preserve the original records, Codex implemented a reversible Deleted folder and tested deletion and restoration on isolated data.

Keep the complete Codex conversation available for the reviewer. The example above documents a rejected application diagnostic. A separate applicant rejection of a specific chat answer has not been verified.
