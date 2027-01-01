# hydro_auth.py
# Microsoft OAuth device-code flow -> Xbox Live -> XSTS -> Minecraft token.
import json, time, urllib.request, urllib.parse, urllib.error

# Public client ID used by many open-source launchers. You can register your
# own Azure app (public client, "Personal Microsoft accounts") and swap it in.
CLIENT_ID = "6c7c1a08-8d5d-4f3e-9f2d-6d6b6f8c1e0a"
SCOPE     = "XboxLive.signin offline_access"
TENANT    = "consumers"

def _post(url, data, headers=None):
    body = urllib.parse.urlencode(data).encode() if isinstance(data, dict) else data
    hdrs = {"Content-Type": "application/x-www-form-urlencoded"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=body, headers=hdrs, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="ignore")
        raise RuntimeError(f"HTTP {e.code}: {detail}") from None


def device_code():
    return _post(
        f"https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/devicecode",
        {"client_id": CLIENT_ID, "scope": SCOPE},
    )


def poll_token(device_code_resp, on_wait=None, timeout=600):
    deadline = time.time() + timeout
    interval = device_code_resp.get("interval", 5)
    while time.time() < deadline:
        time.sleep(interval)
        try:
            tok = _post(
                f"https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/token",
                {
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                    "client_id": CLIENT_ID,
                    "device_code": device_code_resp["device_code"],
                },
            )
        except RuntimeError as e:
            if "authorization_pending" in str(e):
                if on_wait:
                    on_wait()
                continue
            if "slow_down" in str(e):
                interval += 5
                continue
            raise
        return tok["access_token"], tok.get("refresh_token")
    raise TimeoutError("Microsoft sign-in timed out.")


def xbox_live(ms_access_token):
    return _post(
        "https://user.auth.xboxlive.com/user/authenticate",
        json.dumps({
            "Properties": {
                "AuthMethod": "RPS",
                "SiteName": "user.auth.xboxlive.com",
                "RpsTicket": f"d={ms_access_token}",
            },
            "RelyingParty": "http://auth.xboxlive.com",
            "TokenType": "JWT",
        }),
        {"Content-Type": "application/json", "Accept": "application/json"},
    )


def xsts(xbl_token):
    resp = _post(
        "https://xsts.auth.xboxlive.com/xsts/authorize",
        json.dumps({
            "Properties": {
                "SandboxId": "RETAIL",
                "UserTokens": [xbl_token],
            },
            "RelyingParty": "rp://api.minecraftservices.com/",
            "TokenType": "JWT",
        }),
        {"Content-Type": "application/json", "Accept": "application/json"},
    )
    uh = resp["DisplayClaims"]["xui"][0]["uhs"]
    return resp["Token"], uh


def minecraft_token(xsts_token, uhs):
    return _post(
        "https://api.minecraftservices.com/authentication/login_with_xbox",
        json.dumps({"identityToken": f"XBL3.0 x={uhs};{xsts_token}"}),
        {"Content-Type": "application/json", "Accept": "application/json"},
    )


def profile(mc_access_token):
    req = urllib.request.Request(
        "https://api.minecraftservices.com/minecraft/profile",
        headers={"Authorization": f"Bearer {mc_access_token}"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def full_sign_in(progress=None):
    """
    Blocking: prints the code to the console, polls until the user signs in.
    Returns dict: {username, uuid, access_token, refresh_token}
    """
    dc = device_code()
    if progress:
        progress(dc["user_code"], dc["verification_uri"], dc["message"])
    ms, refresh = poll_token(dc)
    xbl = xbox_live(ms)
    xt, uhs = xsts(xbl["Token"])
    mc = minecraft_token(xt, uhs)
    prof = profile(mc["access_token"])
    return {
        "username": prof["name"],
        "uuid": prof["id"],
        "access_token": mc["access_token"],
        "refresh_token": refresh,
    }
