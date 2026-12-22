# Contributing to ONYX

Thank you for your interest in improving **ONYX**!

## Development Setup

```bash
./scripts/setup_native.sh
```

See [`README.md`](../README.md#quick-start) for running the backend, frontend, and Docker `--profile netlab` stack.

## Engineering Rules

1. **Zero fake data:** Every metric, event, and result must carry an explicit provenance label (`REAL`, `SIMULATED`, or `INFERRED`). Run `python3 scripts/check_no_fake_data.py` before opening a PR.
2. **Strict lab isolation:** Never add code that targets, probes, or disrupts the public Tor network or external hosts by default. All experiments must stay confined to `10.66.0.0/16` lab namespaces.
3. **Never commit secrets or captures:** Do not commit `.env` files, tokens, private keys, `.db` files, or `.pcap`/`.pcapng` artifacts.
4. **Least privilege:** Keep privileged network operations strictly inside `backend/labd/` with allow-listed validation.
5. **Keep OpenAPI types in sync:** If you modify FastAPI schemas or routes, regenerate TypeScript types with `./scripts/gen_types.sh`.

## Before Opening a PR

Run the native verification suite:

```bash
make verify-native
```

And use a clear commit message (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`).
