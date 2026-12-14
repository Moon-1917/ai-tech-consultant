# BusinessLabs AI Tech Consultant

A local dashboard for product questions, support email and client proposals. Both the TypeScript inbox and the Python meeting agents use the Python Knowledge Brain over HTTP. The inbox simulates delivery. A human approves proposal exports.

## Start on Windows

Install Python 3.11+ with pip and Node.js 24 with npm. From the folder containing `start.py`, run the following command in PowerShell.

```powershell
python start.py
```

Open [the dashboard](http://127.0.0.1:5173) once startup completes. Keep the console open and press Ctrl+C to stop. First launch needs internet access to set up `.venv`, install the locked Node packages and build the apps. The default ports are 5173 and 8001–8003. To run a second checkout, set `CONSULTANT_PORT_OFFSET` to a positive integer to shift all four ports. Local records live under the ignored `data/` directory.

## Public free demo

The repository includes a Render Blueprint for an open demo (`render.yaml`). [Create the free hosted service](https://render.com/deploy?repo=https%3A%2F%2Fgithub.com%2FMoon-1917%2Fai-tech-consultant) from the repository and select the Free instance. The deployment builds the complete app in Docker, binds the dashboard to the host-provided port and uses a fresh temporary data directory; it never copies the local `data/` folder or `.env`. Twenty public help-center pages are queued on first startup. Because this is an open shared demo, anyone can view or change demo records. Do not enter personal, customer or confidential information. Free-host restarts can erase records and the service may sleep when idle. No provider keys are deployed, so use the labeled offline modes; live model generation requires separately configured credentials and may cost money.

## Configure the provider

Use a private root `.env` based on [.env.example](.env.example). Process variables take priority. The **assignment requires Claude** across all three services. Set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`. The current development profile uses `LLM_PROVIDER=gemini` with `GEMINI_API_KEY` or `GOOGLE_API_KEY`. Clear incompatible model overrides when switching. Live Claude comparisons remain outstanding.

**Knowledge → Ask** defaults to offline evidence. On an indexed copy, try “How do I change my membership plan?” and choose a role, or ask “Which buttons are visible in the admin dashboard screenshot?” after the [five-image pilot](task1-knowledge-brain/README.md). The screen identifies extracted text, reviewed screenshots and approved guidance separately.

For an offline walkthrough set `KNOWLEDGE_DAILY_SYNC=0`, `KNOWLEDGE_VISION=0` and leave provider keys unset. Model-backed answers, drafts, scopes and cloud image processing can incur charges. The desk is for one local operator.

The Inbox defaults to **Offline · Deterministic documentation**. It classifies the message locally, checks each detected question against Knowledge Brain on loopback, cites available documentation and leaves the draft for review. It does not call Gemini or Claude. The **External AI provider** mode is explicit and warns before any potential charge. Gemini and Claude remain optional. No real email is sent.

Under **Knowledge → Sources**, start a 10-article batch or select the full sitemap. The local database is created per checkout. While running, the scheduler checks for a new UTC day and performs the daily sync. Set `KNOWLEDGE_DAILY_SYNC=0` for manual control. In **Meetings**, choose [Offline demonstration](task3-meeting-to-scope/README.md) for a local scope, estimate and proposal. Reuse the project name for follow-ups.

## Delete and restore

Select a meeting or email, or expand a question in **Knowledge → Expert review**. Choose **Delete** and confirm. Open **Deleted** in the same section and choose **Restore** to bring it back. The app retains stored records and history. This action does not erase sensitive data from the computer.

- Meetings keep their version numbers and any prior approvals. A completed scope still applies to follow-ups. Restore an unfinished predecessor to process it.
- Emails keep their drafts, delivery state and approval history. Restoring an email never sends it.
- Deleting an expert question hides its answer from new searches. Earlier citation links still work. Restoring the question restores its prior publication state, including any unpublished draft.

Restart the launcher after an update so all services and the dashboard use the same version.

## Verify

Run `python start.py --setup-only` to prepare dependencies without serving the UI. Run `python verify.py` for offline tests and a frontend build. See [API and architecture](DESIGN.md), [measurements and benchmark commands](EVALS.md), [Codex log](AI_LOG.md), [completion checklist](IMPLEMENTATION_STATUS.md) and [demo guide](DEMO.md).
