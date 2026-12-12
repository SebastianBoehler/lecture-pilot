# LecturePilot

LecturePilot is a self-hosted study workspace for one learner. Create a course,
set an exam date and a daily study budget, and upload your own files or folders.
This baseline stores your materials, learning profile and preferences locally.
Study activities are being rebuilt on top of it.

## Start locally

Use a private machine with Docker and Docker Compose. The first build needs
internet access to download dependencies, speech assets and compiler packages.

1. Copy the settings with `cp .env.local.example .env.local`.
2. Edit `.env.local`. Set `LECTUREPILOT_MODEL` to a provider-prefixed model
   you can access and set its key. Use `OPENAI_API_KEY` for `openai/`,
   `GEMINI_API_KEY` for `gemini/` or `google/`, or `OPENROUTER_API_KEY` for
   `openrouter/`. Only the API container receives these keys.
3. Run `./scripts/start-local.sh` from the checkout.
4. Open [LecturePilot](http://127.0.0.1:5173).
   [Readiness](http://127.0.0.1:5173/api/ready) checks storage, provider
   configuration and the two document services. It makes no paid request and
   cannot verify model access or key validity.

The script starts the web app, API, LaTeX compiler and document converter.
Only the web port is published. The web server forwards `/api/` to the API
on loopback and preserves the browser's Host header. Keep the app on this machine.
There is no login. Local processes can read, change or delete your data.

To inspect the API logs or stop the services, run the corresponding command.

```sh
docker compose --project-directory . --env-file .env.local -f deploy/compose.yml logs api
docker compose --project-directory . --env-file .env.local -f deploy/compose.yml down
```

## Workspace and provider use

The default workspace is `.lecturepilot/` in the checkout. Start with an empty
directory. The API refuses existing unrecognized data and does not migrate it.
Keep any previous workspace separate and set `LECTUREPILOT_WORKSPACE_ROOT` to
a new empty directory. Back up the entire workspace while the app is stopped.

Uploading indexes files locally. Model requests can send selected course
content, learner answers and images to your provider and may incur charges.
The API records request metadata and token usage in `model-usage.jsonl`.
See [Security](SECURITY.md) for the trust boundary.

## Development

Use Python 3.12, Node.js 22, uv, and LibreOffice with Impress for the converter
tests. From the repository root, run the following commands.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
pip install -c apps/api/requirements.lock -e "apps/api[test,agent]" -e apps/latex-compiler
npm ci
npm run verify:api
npm run verify:web
```

For direct API development, `npm run dev:api` listens at `http://127.0.0.1:8000`.
Use a separate workspace if the Compose app is running. Set the two service URLs
to reachable endpoints or leave them empty when testing only local file operations.
The Compose stack supplies its own internal URLs.

See the [API contract](apps/api/README.md), [documentation](docs/README.md)
and [contribution guide](CONTRIBUTING.md).
