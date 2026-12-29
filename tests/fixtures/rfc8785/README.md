# RFC 8785 interoperability test vectors

The JSON input/output pairs in this directory are copied from the public test corpus maintained in the upstream `cyberphone/json-canonicalization` repository:

- Upstream directory: https://github.com/cyberphone/json-canonicalization/tree/master/testdata
- Input fixtures: `testdata/input`
- Expected canonical output: `testdata/output`
- Upstream copyright: Copyright 2018 Anders Rundgren
- Licence: Apache License, Version 2.0; see https://www.apache.org/licenses/LICENSE-2.0 and the upstream `LICENSE` file.

These fixtures are third-party interoperability test data, not DVB-AROS implementation code. They cover arrays, object structures, locale-independent property ordering, Unicode, strings and numeric serialisation. The separate 100-million-value ES6 floating-point corpus documented upstream is not included in this commit; it is a distinct extended stress test.
