"""Signs in to Nightshift on a real Proxmox VE through a small OpenID provider of our own.
Usage: real_openid.py PORT https://NODE:8008 (used by real_cluster.sh, which first makes the realm and the user anna in Proxmox)"""
import base64
import http.server
import json
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ME = f"http://10.9.0.1:{sys.argv[1]}"
KEY = tempfile.NamedTemporaryFile(suffix=".pem")
CODES = {}


def openssl(*a, data=None):
    return subprocess.run(["openssl", *a], input=data, capture_output=True, check=True).stdout


def b64(x):
    return base64.urlsafe_b64encode(x if isinstance(x, bytes) else json.dumps(x).encode()).rstrip(b"=").decode()


class Provider(http.server.BaseHTTPRequestHandler):
    def out(self, d):
        b = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        path, _, query = self.path.partition("?")
        q = dict(urllib.parse.parse_qsl(query))
        if path == "/.well-known/openid-configuration":
            return self.out({"issuer": ME, "authorization_endpoint": f"{ME}/authorize", "token_endpoint": f"{ME}/token", "userinfo_endpoint": f"{ME}/me", "jwks_uri": f"{ME}/keys",
                             "response_types_supported": ["code"], "subject_types_supported": ["public"], "id_token_signing_alg_values_supported": ["RS256"], "scopes_supported": ["openid", "email", "profile"]})
        if path == "/keys":
            n = bytes.fromhex(openssl("rsa", "-in", KEY.name, "-noout", "-modulus").decode().strip().partition("=")[2])
            return self.out({"keys": [{"kty": "RSA", "use": "sig", "alg": "RS256", "kid": "1", "n": b64(n), "e": "AQAB"}]})
        if path == "/me":
            return self.out({"sub": "1", "preferred_username": "anna"})
        if path == "/authorize":
            CODES["abc"] = q
            self.send_response(302)
            self.send_header("Location", f"{q['redirect_uri']}?" + urllib.parse.urlencode({"code": "abc", "state": q["state"]}))
            self.send_header("Content-Length", "0")
            return self.end_headers()
        self.send_error(404)

    def do_POST(self):
        q = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode()))
        was, now = CODES.pop(q.get("code"), {}), int(time.time())
        if q.get("redirect_uri") != was.get("redirect_uri"):
            return self.send_error(400)
        text = b64({"alg": "RS256", "kid": "1"}) + "." + b64({"iss": ME, "sub": "1", "aud": "nightshift", "iat": now, "exp": now + 300, "nonce": was.get("nonce"), "preferred_username": "anna"})
        self.out({"access_token": "x", "token_type": "Bearer", "expires_in": 300, "id_token": text + "." + b64(openssl("dgst", "-sha256", "-sign", KEY.name, data=text.encode()))})


def main():
    openssl("genrsa", "-out", KEY.name, "2048")
    server = http.server.ThreadingHTTPServer(("10.9.0.1", int(sys.argv[1])), Provider)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    site, ctx = sys.argv[2], ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE

    def ask(op, key="", **body):
        r = urllib.request.Request(f"{site}/api/{op}", json.dumps(body).encode(), {"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})})
        try:
            with urllib.request.urlopen(r, timeout=60, context=ctx) as f:
                return json.load(f)
        except urllib.error.HTTPError as e:
            return json.load(e)

    def back():
        a = ask("sso", realm="sso")
        print({**a, "url": str(a.get("url"))[:60]})
        opener = urllib.request.build_opener(type("Stay", (urllib.request.HTTPRedirectHandler,), {"redirect_request": lambda *_: None}))
        try:
            opener.open(a["url"], timeout=30)
        except urllib.error.HTTPError as e:
            to = e.headers["Location"]
        assert to.startswith(site + "?"), to
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(to).query))
        assert q["state"] == a["state"]
        return q
    q = back()
    a = ask("ssoback", state=q["state"], code=q["code"])
    assert a.get("user") == "anna@sso", a
    assert ask("overview", a["session"])["role"] == 1
    assert ask("ssoback", state=q["state"], code=q["code"])["code"] == 401
    assert ask("ssoback", state=back()["state"], code="wrong")["code"] == 401
    print("signed in as", a["user"])


main()
