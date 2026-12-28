# Fidelity tests

These tests encode the guarantees the owner holds (docs/mvp_spec.md section 9.4):

- **M-5** verse text is copied from the canon, byte for byte, and never passes through a model
- **M-7** teacher content comes only from stored segments; otherwise the lesson is canon-only
- **M-8** only the two generated parts are generated, labelled, and validated before send
- **M-13** no transcript text exists anywhere in the git repository

Anyone may add stricter cases. Deleting, skipping or loosening a test here needs the
owner's decision. Production code must not special-case test inputs to pass them.
