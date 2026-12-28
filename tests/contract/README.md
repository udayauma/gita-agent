# Contract tests

Tests that call real services (Vertex AI, Cloud Storage, SMTP, YouTube). They run only
when `GITA_LIVE_TESTS=1` is set, never in CI on pull requests, and cost real money.
Unit tests in `tests/unit/` must never call a real service.
