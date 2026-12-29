# RFC 8785 canonicalisation conformance

## Purpose

DVB-AROS uses RFC 8785 JSON Canonicalization Scheme (JCS) for deterministic dataset-manifest digests. A matching SHA-256 digest establishes consistency with the registered canonical manifest; it does not prove source authenticity, ownership or licence validity.

## Upstream interoperability fixtures

The test suite imports the six input/output pairs from Anders Rundgren's upstream `cyberphone/json-canonicalization` test corpus under its Apache License 2.0. Attribution and source details are recorded in `tests/fixtures/rfc8785/README.md`.

The parametrised test in `tests/test_rfc8785_conformance.py` compares the canonicalizer's output byte-for-byte with each expected output. Unlike self-referential unit tests, these fixtures provide externally authored expected results.

## Scope and limitations

The six upstream JSON fixture pairs cover arrays, nested structures, property ordering, Unicode, string escaping and representative numeric serialization. The upstream repository separately documents a generated 100-million-value IEEE-754/ES6 number corpus. That very large corpus is not vendored or claimed as executed by this project.

The current test is an interoperability check against the six published JSON fixtures, not a formal certification of every RFC 8785 edge case or every possible IEEE-754 input. In particular, independent review of the number-serialization implementation and an appropriately sized reproducible floating-point stress run remain follow-up work.

## Reproduction

Run:

```bash
python -m pytest -q tests/test_rfc8785_conformance.py
```
