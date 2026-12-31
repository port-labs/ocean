# Contributing to the Notion integration

## Running locally

```bash
make install
cp .env.example .env   # fill in Port credentials and OCEAN__INTEGRATION__CONFIG__NOTION_TOKEN
make run
```

## Live events locally

Notion only delivers webhooks to public HTTPS URLs, so tunnel the integration's port. Ocean listens on 8000.

```bash
ngrok http 8000
OCEAN__BASE_URL=https://<your-tunnel>.ngrok-free.app make run
```

Then create the subscription in Notion for `https://<your-tunnel>.ngrok-free.app/integration/webhook`, as the README describes.

## Tests

```bash
make test               # unit tests
make test/integration   # full resync through the default mapping
make lint
```
