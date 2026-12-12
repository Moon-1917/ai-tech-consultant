# Offline service integration

After installing the root Python requirements and building the TypeScript inbox with `npm ci` and `npm run build`, run this command at the repository root in the project virtual environment.

```sh
python -m pytest -q tests/integration/test_services.py
```

The test starts three services on temporary loopback ports. It writes a synthetic expert answer through the Knowledge Brain HTTP API and requires both generated artifacts to cite that exact approval version. It checks inbox review persistence across a process restart and verifies that a proposal can be exported only after human review and approval. The two test-only server bootstraps supply deterministic Gemini transport fixtures. Temporary databases, logs and placeholder credentials are isolated from the running application. No model-quality or cost benchmark is produced.
