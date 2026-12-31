# Contributing to the Notion integration

## Running locally

```bash
make install
cp .env.example .env   # fill in Port credentials and OCEAN__INTEGRATION__CONFIG__NOTION_TOKEN
make run
```

## Tests

```bash
make test               # unit tests
make test/integration   # full resync through the default mapping
make lint
```
