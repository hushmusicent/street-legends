#!/usr/bin/env python3
"""Street Legends login fix v1 (2026-12-29).

1. Login accepts username OR character name, case-insensitive, trimmed,
   internal whitespace normalized ("Mayor Veno" matches username
   "mayor veno", name "Mayor Veno", or username "mayorveno").
   Password still required and bcrypt-verified. Missing/legacy
   password_hash returns "Account needs password reset".
2. One-time owner reset: this patch generates a random 10-character
   code at run time, stores ONLY its SHA-256 hash + 48h expiry in
   backend/server.py, and prints the code ONCE in the terminal.
   POST /api/auth/owner-reset {username, code, new_password} verifies
   the code (constant-time), expiry, and single-use (DB collection
   owner_reset_used), then sets the new password hash. The endpoint
   is inert after use or expiry.
3. Forgot-password behavior unchanged (generic message, no leak).

Idempotent: a second run detects the existing code hash / endpoint,
does NOT generate a new code, and prints LOGIN_FIX_OK. The code from
the first run stands.

Run in the Street Legends Emergent project terminal at /app, then Deploy.
"""
import hashlib
import os
import re
import secrets
import sys
from datetime import datetime, timedelta, timezone

PACKAGE = "com.emergent.streetempiretest.xfvyzd"
ROOT = os.getcwd()
SERVER = os.path.join(ROOT, "backend", "server.py")
APP_JSON = os.path.join(ROOT, "frontend", "app.json")

LOGIN_MARKER = "LOGIN_FIX_V1 login"
BLOCK_BEGIN = "# === LOGIN_FIX_V1 BEGIN ==="
BLOCK_END = "# === LOGIN_FIX_V1 END ==="

# Unambiguous alphabet (no 0/O, 1/I/L) - easy to copy from a phone screen.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

NEW_LOGIN = '''@api_router.post("/auth/login")
async def login(data: AuthLogin):
    """Login with username or character name + password. LOGIN_FIX_V1 login"""
    player = await _resolve_player_identity(data.username)
    if not player:
        raise HTTPException(status_code=401, detail="Invalid username or password")

    stored_hash = player.get("password_hash") or ""
    if not stored_hash:
        raise HTTPException(status_code=401, detail="Account needs password reset")
    try:
        password_ok = pwd_context.verify(data.password, stored_hash)
    except Exception:
        password_ok = False
        raise HTTPException(status_code=401, detail="Account needs password reset")
    if not password_ok:
        raise HTTPException(status_code=401, detail="Invalid username or password")

    await db.players.update_one(
        {"id": player["id"]},
        {"$set": {"last_active": datetime.utcnow()}}
    )
    return Player(**player)

'''

# Inserted before app.include_router(api_router) so the route registers.
# __CODE_HASH__ and __EXPIRY_ISO__ are filled in at patch run time.
INSERT_BLOCK = '''# === LOGIN_FIX_V1 BEGIN ===
# Login identity resolution + one-time owner password reset (2026-12-29).
# Owner-reset endpoint is inert after the code is used once or expires;
# only the SHA-256 hash of the code is stored here, never the code.
_OWNER_RESET_CODE_HASH = "__CODE_HASH__"
_OWNER_RESET_EXPIRES_ISO = "__EXPIRY_ISO__"


def _norm_identity(value):
    return " ".join(str(value or "").strip().lower().split())


def _identity_regex(value):
    tokens = [t for t in re.split(r"[\\s_\\-]+", _norm_identity(value)) if t]
    if not tokens:
        return None
    return "^" + r"[\\s_\\-]*".join(re.escape(t) for t in tokens) + "$"


async def _resolve_player_identity(identifier):
    """Resolve username OR character name, case/space-insensitive.

    "Mayor Veno" matches username "mayor veno", name "Mayor Veno",
    or username "mayorveno". Exact username wins over name so existing
    logins keep resolving to the same account. Password is still
    required by the caller - this only finds the account.
    """
    norm = _norm_identity(identifier)
    if not norm:
        return None
    player = await db.players.find_one({"username": norm})
    if player:
        return player
    pattern = _identity_regex(identifier)
    if not pattern:
        return None
    cursor = db.players.find({
        "$or": [
            {"username": {"$regex": pattern, "$options": "i"}},
            {"name": {"$regex": pattern, "$options": "i"}},
        ]
    })
    candidates = await cursor.to_list(10)
    if not candidates:
        return None
    for cand in candidates:
        if _norm_identity(cand.get("username")) == norm:
            return cand
    for cand in candidates:
        if _norm_identity(cand.get("name")) == norm:
            return cand
    return candidates[0]


def _owner_reset_code_ok(code, stored_hash, expires_iso, now=None):
    import hashlib as _hashlib
    import hmac as _hmac
    if not code or not stored_hash or not expires_iso:
        return False
    try:
        expires = datetime.fromisoformat(expires_iso)
    except Exception:
        return False
    if expires.tzinfo is not None:
        expires = expires.replace(tzinfo=None)
    if (now or datetime.utcnow()) >= expires:
        return False
    digest = _hashlib.sha256(str(code).strip().upper().encode()).hexdigest()
    return _hmac.compare_digest(digest, stored_hash)


class OwnerResetRequest(BaseModel):
    username: str
    code: str
    new_password: str


@api_router.post("/auth/owner-reset")
async def owner_reset(data: OwnerResetRequest):
    # One-time owner reset. Inert after use/expiry. Generic errors only.
    if len(data.new_password or "") < 4:
        raise HTTPException(status_code=400, detail="Password must be at least 4 characters")
    if not _owner_reset_code_ok(data.code, _OWNER_RESET_CODE_HASH,
                                 _OWNER_RESET_EXPIRES_ISO):
        raise HTTPException(status_code=401, detail="Invalid or expired reset code")
    player = await _resolve_player_identity(data.username)
    if not player:
        raise HTTPException(status_code=401, detail="Invalid or expired reset code")
    # Single-use: claim the code in the DB before applying the change.
    try:
        await db.owner_reset_used.insert_one({
            "_id": _OWNER_RESET_CODE_HASH,
            "player_id": player["id"],
            "used_at": datetime.utcnow(),
        })
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired reset code")
    updates = {"password_hash": pwd_context.hash(data.new_password)}
    # Keep username in the normalized form the owner typed, if free, so
    # plain login with that exact spelling works afterwards.
    norm = _norm_identity(data.username)
    if norm and _norm_identity(player.get("username")) != norm:
        clash = await db.players.find_one({"username": norm})
        if not clash:
            updates["username"] = norm
    result = await db.players.update_one(
        {"id": player["id"]}, {"$set": updates})
    if getattr(result, "matched_count", 0) == 0:
        raise HTTPException(status_code=401, detail="Invalid or expired reset code")
    logger.info(f"Owner password reset completed for player {player['id']}")
    return {"message": "Password has been reset successfully. You can now login with your new password.",
            "success": True}
# === LOGIN_FIX_V1 END ===

'''


def identity_ok():
    try:
        with open(APP_JSON, "r", encoding="utf-8", errors="ignore") as f:
            return PACKAGE in f.read()
    except OSError:
        return False


def main():
    if not identity_ok():
        print("LOGIN_FIX_WRONG_PROJECT")
        return 1
    if not os.path.isfile(SERVER):
        print("WARNING: backend/server.py not found - nothing patched")
        print("LOGIN_FIX_FAILED")
        return 1

    with open(SERVER, "r", encoding="utf-8", errors="ignore") as f:
        text = f.read()
    original = text
    code_to_print = None
    expiry_to_print = None

    # --- 1. Login function replacement (tolerant anchor) ---
    if LOGIN_MARKER in text:
        print("SKIP: login already patched")
    else:
        pattern = re.compile(
            r'@api_router\.post\(["\']/auth/login["\']\)\s*\n'
            r'async def login\(.*?\n'
            r'(?=\n# =|\n@api_router\.|\nclass |\Z)',
            re.DOTALL,
        )
        matches = pattern.findall(text)
        if len(matches) == 1:
            text = pattern.sub(lambda m: NEW_LOGIN, text, count=1)
            print("OK: login accepts username or character name")
        elif len(matches) == 0:
            print("WARNING: login anchor not found - login unchanged, "
                  "owner reset still installed")
        else:
            print(f"WARNING: {len(matches)} login anchors found - "
                  "login unchanged, owner reset still installed")

    # --- 2. Owner-reset block (generate code once, never regenerate) ---
    if BLOCK_BEGIN in text and "_OWNER_RESET_CODE_HASH" in text:
        print("SKIP: owner reset already installed - code from first run stands")
    else:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(10))
        code_hash = hashlib.sha256(code.encode()).hexdigest()
        expiry = datetime.now(timezone.utc) + timedelta(hours=48)
        expiry_iso = expiry.replace(tzinfo=None).isoformat()
        block = (INSERT_BLOCK
                 .replace("__CODE_HASH__", code_hash)
                 .replace("__EXPIRY_ISO__", expiry_iso))
        anchor = "app.include_router(api_router)"
        if anchor in text:
            text = text.replace(anchor, block + anchor, 1)
            print("OK: owner reset endpoint installed before router include")
        else:
            print("WARNING: app.include_router(api_router) anchor not found - "
                  "appending owner reset block at end of file; route may "
                  "not register, send screenshot of this output")
            text = text.rstrip() + "\n\n" + block
        code_to_print = code
        expiry_to_print = expiry.strftime("%Y-%m-%d %H:%M UTC")

    # Always write in the right project, even if an anchor missed.
    if text != original:
        with open(SERVER, "w", encoding="utf-8") as f:
            f.write(text)
        print("OK: backend/server.py written")
    else:
        print("SKIP: backend/server.py already up to date")

    if code_to_print:
        print("")
        print("=" * 56)
        print("YOUR ONE-TIME OWNER RESET CODE (copy it now):")
        print("")
        print("    " + code_to_print)
        print("")
        print(f"Expires {expiry_to_print} (48 hours). Works once.")
        print("Do not send this code to anybody.")
        print("=" * 56)
        print("")

    print("LOGIN_FIX_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
