## Summary

<!-- What does this change do, and why? Link the issue it closes: "Closes #123". -->

## Type of change

- [ ] Bug fix
- [ ] New feature
- [ ] Refactor (no behaviour change)
- [ ] Documentation
- [ ] Build / CI / tooling

## How it was tested

<!-- Commands run, new tests added, manual checks. -->

## Checklist

- [ ] `make check` passes (ruff, mypy, gitleaks, policy hooks)
- [ ] `make test` passes against a PostgreSQL test database
- [ ] New behaviour is covered by tests
- [ ] No new database columns or tables were added without a migration plan
- [ ] The AI assistant still cannot create, update or delete users, or delete projects
- [ ] No secrets, `.env` files or local databases are committed
