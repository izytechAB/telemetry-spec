#!/usr/bin/env python3
"""Validate every examples/*.json against the schema of its "kind".

Usage:  python3 tools/validate.py            (from the repository root)
Needs:  pip install jsonschema referencing
Also checks that every schema is itself a valid JSON Schema 2020-12 document.
Exit status 0 = everything valid, 1 = at least one failure.
"""
import glob, json, os, sys
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
schemas = {}
for path in sorted(glob.glob(os.path.join(root, "schemas", "*.schema.json"))):
    doc = json.load(open(path))
    Draft202012Validator.check_schema(doc)
    schemas[os.path.basename(path)[: -len(".schema.json")]] = doc
registry = Registry().with_resources(
    (d["$id"], Resource.from_contents(d)) for d in schemas.values()
)
fail = 0
print("schemas checked: %d" % len(schemas))
for path in sorted(glob.glob(os.path.join(root, "examples", "*.json"))):
    name = os.path.basename(path)
    msg = json.load(open(path))
    kind = msg.get("kind")
    ok = True
    for label in (kind, "message"):
        if label not in schemas:
            print("FAIL %-45s no schema for kind %r" % (name, kind)); ok = False; break
        v = Draft202012Validator(schemas[label], registry=registry, format_checker=FormatChecker())
        errs = sorted(v.iter_errors(msg), key=lambda e: list(e.path))
        for e in errs:
            ok = False
            print("FAIL %-45s [%s] %s: %s" % (name, label, "/".join(map(str, e.path)), e.message[:200]))
    if ok:
        print("ok   %-45s kind=%s" % (name, kind))
    else:
        fail += 1
print("%d failure(s)" % fail)
sys.exit(1 if fail else 0)
