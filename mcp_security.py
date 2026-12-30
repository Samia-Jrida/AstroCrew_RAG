"""AstroCrew (MaintiDoc Astro) — jetons signés partagés par les agents, l'interface et le serveur MCP (ticket 4).

* Jeton UTILISATEUR : identité + rôle, signé (HMAC-SHA256), durée limitée. Émis à la connexion
  (astro_security.login) ; le serveur MCP le vérifie à CHAQUE appel d'outil.
* Jeton d'APPROBATION : émis uniquement quand un humain clique « Confirmer » sur le brouillon d'une demande. Il est
  lié à l'utilisateur, au type de demande et à l'empreinte EXACTE de l'objet et de la description : toute
  modification impose une nouvelle validation. Son empreinte sert de clé d'idempotence côté serveur (pas de
  création en double). Le modèle ne peut pas en fabriquer : il n'a pas le secret.

Le secret est injecté par variable d'environnement (MAINTIDOC_MCP_SECRET), jamais écrit dans le code ni dans Git.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time

SECRET_ENV = "MAINTIDOC_MCP_SECRET"


def get_secret() -> bytes:
    """Secret de signature. S'il n'est pas défini, on en crée un pour la session (hérité par le serveur MCP
    lancé en sous-processus, qui reçoit le même environnement)."""
    if not os.environ.get(SECRET_ENV):
        os.environ[SECRET_ENV] = secrets.token_hex(32)
    return os.environ[SECRET_ENV].encode()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign(payload: dict) -> str:
    body = _b64(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode())
    sig = _b64(hmac.new(get_secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def verify(token: str) -> dict:
    """Retourne le contenu du jeton ou lève ValueError (signature invalide, format, expiration)."""
    try:
        body, sig = token.split(".", 1)
    except (AttributeError, ValueError):
        raise ValueError("jeton mal formé") from None
    expected = _b64(hmac.new(get_secret(), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        raise ValueError("signature invalide")
    payload = json.loads(_unb64(body))
    if payload.get("exp", 0) < time.time():
        raise ValueError("jeton expiré")
    return payload


def content_hash(kind: str, subject: str, description: str) -> str:
    return hashlib.sha256(f"{kind}\n{subject}\n{description}".encode("utf-8")).hexdigest()


def issue_approval_token(user_id: str, kind: str, subject: str, description: str, ttl_s: int = 900) -> str:
    """À appeler UNIQUEMENT depuis l'action humaine « Confirmer » (interface), jamais par le modèle."""
    return sign({"typ": "approval", "sub": user_id, "kind": kind,
                 "content_sha256": content_hash(kind, subject, description),
                 "nonce": secrets.token_hex(8), "exp": int(time.time()) + ttl_s})
