# BusinessLabs AI Tech Consultant

A local support and scoping desk for a software business. Ask a product question, review a proposed email or turn a client meeting into a scope, task estimate and proposal. The inbox simulates delivery. A human controls client proposal export.

## Run

Install Python 3.11+ with pip and Node 24 with npm. From the repository root run:

```sh
python start.py
```

Open http://127.0.0.1:5173. The launcher sets up a local Python environment, installs locked Node packages, builds the applications and starts all three services. The first run needs internet access. Press Ctrl+C to stop. Local records live under `data/`.

Copy `.env.example` to `.env` and supply `ANTHROPIC_API_KEY` when ready to make paid model calls. With the key absent, you can ingest text, manage expert answers, import meetings, inspect the review queues and run deterministic tests. Start a small sync under **Knowledge**. Enable screenshot interpretation with `KNOWLEDGE_VISION=1` when you authorize vision costs.

The Python Knowledge Brain serves both the TypeScript inbox and Python meeting agents over HTTP. API references, tests and evaluation instructions live in [DESIGN.md](DESIGN.md), [EVALS.md](EVALS.md) and [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

