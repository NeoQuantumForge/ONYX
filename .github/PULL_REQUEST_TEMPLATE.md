## Summary

<!-- Briefly describe what changed and why. -->

## Type of Change

- [ ] Bug fix
- [ ] New feature
- [ ] Security hardening / isolation fix
- [ ] Documentation
- [ ] Refactor / performance

## Checklist

- [ ] No secrets, `.env` files, tokens, `.db`, or `.pcap`/`.pcapng` artifacts committed
- [ ] Provenance labels (`REAL` / `SIMULATED` / `INFERRED`) remain accurate (`scripts/check_no_fake_data.py` passes)
- [ ] Lab isolation preserved (confined to private `TestingTorNetwork` / RFC 1918 lab CIDRs)
- [ ] Relevant tests/checks pass (`make verify-native`)
