#!/usr/bin/env python3
"""Reference signer/verifier for the optional 'auth' member (HMAC-SHA-256).

Signed input = the message exactly as serialized, with the final
,"auth":{...} member removed (so the input is still a complete JSON object).

  python3 tools/hmac_sign.py sign   KID KEYFILE < message.json  > signed.json
  python3 tools/hmac_sign.py verify KEYFILE < signed.json

The sign command re-serializes compactly (separators , and :), appends the
auth member and prints one line, which is what goes into one datagram.
"""
import base64, hashlib, hmac, json, re, sys

def sign(msg: dict, kid: str, key: bytes) -> bytes:
    msg = {k: v for k, v in msg.items() if k != "auth"}
    body = json.dumps(msg, separators=(",", ":"), ensure_ascii=False).encode()
    mac = hmac.new(key, body, hashlib.sha256).digest()
    sig = base64.urlsafe_b64encode(mac).rstrip(b"=")
    auth = b',"auth":{"kid":%s,"alg":"hmac-sha256","sig":"%s"}' % (json.dumps(kid).encode(), sig)
    return body[:-1] + auth + b"}"

_AUTH = re.compile(rb',"auth":\{"kid":"([^"\\]{1,32})","alg":"hmac-sha256","sig":"([A-Za-z0-9_-]{43})"\}\}\s*$')

def verify(raw: bytes, key: bytes) -> bool:
    m = _AUTH.search(raw)
    if not m:
        return False
    signed = raw[: m.start()] + b"}"
    mac = hmac.new(key, signed, hashlib.sha256).digest()
    want = base64.urlsafe_b64encode(mac).rstrip(b"=")
    return hmac.compare_digest(want, m.group(2))

if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "sign":
        sys.stdout.buffer.write(sign(json.load(sys.stdin), sys.argv[2], open(sys.argv[3], "rb").read().strip()) + b"\n")
    elif len(sys.argv) == 3 and sys.argv[1] == "verify":
        ok = verify(sys.stdin.buffer.read(), open(sys.argv[2], "rb").read().strip())
        print("valid" if ok else "INVALID"); sys.exit(0 if ok else 1)
    else:
        sys.exit(__doc__)
