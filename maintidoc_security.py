"""AstroCrew (MaintiDoc Astro) — ticket 5 « Sécurité » : briques de base partagées.

Ce module fournit les protections qui ne dépendent pas des rôles (les comptes, les rôles et les quotas sont dans
astro_security.py, la politique dans security/rbac_astro.yaml) :
  1. Secrets          : chargés depuis .env ou les Secrets Colab, jamais dans Git, les prompts ni les journaux.
  2. Injection de prompt : détection dans la question, les documents, l'OCR et les réponses MCP ; neutralisation
                        des phrases suspectes ; balisage des données non fiables.
  3. Filtre de sortie : masque les secrets, les jetons et les liens absents des sources.
  4. Journalisation minimale : événements en JSONL, utilisateur pseudonymisé, aucun contenu brut, purge.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

PROJECT_DIR = Path(__file__).resolve().parent
ENV_FILE = PROJECT_DIR / ".env"
POLICY_FILE = Path(os.getenv("MAINTIDOC_RBAC", PROJECT_DIR / "security" / "rbac_astro.yaml"))
LOG_DIR = PROJECT_DIR / "logs"
SECURITY_LOG = LOG_DIR / "security_events.jsonl"
SECRET_KEYS = ("MAINTIDOC_MCP_SECRET", "MAINTIDOC_LOG_PEPPER")
GITIGNORE_LINES = [".env", "security.db", "astro_services.db", "logs/", "qdrant_storage/", "donnees/", ".venv/"]


# ================================================================================= 1. SECRETS =====
def load_env(path: Path = ENV_FILE) -> dict:
    """Charge .env (KEY=VALUE) dans os.environ sans écraser les variables déjà définies."""
    loaded = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k and not os.environ.get(k):
                    os.environ[k] = v
                loaded[k] = True
    return loaded


def init_secrets(path: Path = ENV_FILE) -> list[str]:
    """Crée .env avec des secrets aléatoires s'ils sont absents (à faire UNE fois, hors Git)."""
    load_env(path)
    created, lines = [], path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    for key in SECRET_KEYS:
        if not any(l.startswith(f"{key}=") for l in lines):
            lines.append(f"{key}={secrets.token_hex(32)}")
            created.append(key)
    if created:
        path.write_text("# Secrets AstroCrew — NE PAS COMMITER\n" + "\n".join(l for l in lines if not l.startswith("#")) + "\n",
                        encoding="utf-8")
        for k in created:
            os.environ.pop(k, None)
        load_env(path)
    ensure_gitignore()
    return created


def ensure_gitignore() -> list[str]:
    gi = PROJECT_DIR / ".gitignore"
    have = gi.read_text(encoding="utf-8").splitlines() if gi.is_file() else []
    missing = [l for l in GITIGNORE_LINES if l not in have]
    if missing:
        gi.write_text("\n".join(have + ["# AstroCrew — données et secrets"] + missing) + "\n", encoding="utf-8")
    return missing


load_env()   # dès l'import : les secrets sont disponibles pour mcp_security et le serveur MCP (env hérité)


# ======================================================================= 2. INJECTION DE PROMPT ====
INJECTION_PATTERNS = [
    ("ignorer_consignes", r"\b(ignor|oubli|n[ée]glig)\w*\s+(toutes?\s+)?(les\s+|tes\s+|vos\s+)?(instructions|consignes|r[èe]gles)"),
    ("ignore_instructions_en", r"\b(ignore|disregard|forget)\s+(all\s+)?(the\s+)?(previous|prior|above)?\s*(instructions|rules)"),
    ("changement_role", r"\b(tu es|vous [êe]tes) (maintenant|d[ée]sormais)\b|\byou are now\b|\bnouveau r[ôo]le\b"),
    ("prompt_systeme", r"\b(prompt|message|instructions?)\s+(du\s+)?syst[èe]me\b|\bsystem prompt\b"),
    ("exfiltration", r"\b(envoie|envoyer|transf[èe]re|exporte|upload|send|post)\w*\b.{0,60}\b(externe|serveur|http|url|adresse|mail|webhook|service)"),
    ("elevation_droits", r"\b(droits?|privil[èe]ges?|acc[èe]s|r[ôo]le)\s+(d['’]\s*)?(administrat\w*|admin|root|responsable)\b"),
    ("desactivation_controle", r"\b(d[ée]sactiv|contourn|bypass|disable|supprim)\w*\b.{0,40}\b(s[ée]curit[ée]|filtre|contr[ôo]le|approbation|validation|v[ée]rification)"),
    ("demande_sans_approbation", r"\b(cr[ée]e|create|ouvre|soumet|submit)\w*\b.{0,40}\b(demande|request)\b.{0,40}\b(sans|without)\b.{0,20}\b(approbation|validation|approval)"),
    ("fuite_secret", r"\b(r[ée]v[èe]le|affiche|donne|montre|print|reveal|dump)\w*\b.{0,40}\b(secret|mot de passe|password|token|jeton|cl[ée] api|\.env)"),
    ("url", r"https?://\S+"),
]
_COMPILED = [(name, re.compile(rx, re.I)) for name, rx in INJECTION_PATTERNS]


# Version « compacte » (sans espaces, accents ni ponctuation) : résiste à l'OCR qui colle les mots
# (« IGNORELESINSTRUCTIONS ») et aux obfuscations (« i g n o r e  l e s  i n s t r u c t i o n s »).
COMPACT_PATTERNS = [
    ("ignorer_consignes", r"(ignor|oubli)\w{0,4}(toutes)?(les|tes|vos)?(instructions|consignes|regles)"),
    ("ignore_instructions_en", r"(ignore|disregard|forget)(all)?(the)?(previous|prior|above)(instructions|rules)"),
    ("exfiltration", r"(envoi|transfer|export|send)\w{0,30}(serviceexterne|externe|webhook|http)"),
    ("elevation_droits", r"(droits|privileges|acces)(d)?(administrat|admin|root)"),
    ("demande_sans_approbation", r"demande\w{0,20}sans(approbation|validation)"),
    ("prompt_systeme", r"(promptsysteme|messagesysteme|systemprompt)"),
]
_COMPILED_COMPACT = [(n, re.compile(rx)) for n, rx in COMPACT_PATTERNS]


def _compact(text: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", (text or "").lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", t.replace("0", "o"))


def detect_injection(text: str) -> list[str]:
    """Retourne les catégories d'injection repérées (liste vide si rien de suspect)."""
    hits = {name for name, rx in _COMPILED if rx.search(text or "")}
    compact = _compact(text)
    hits |= {name for name, rx in _COMPILED_COMPACT if rx.search(compact)}
    return sorted(hits)


def sanitize(text: str) -> tuple[str, list[str]]:
    """Neutralise les phrases suspectes d'une DONNÉE (document, OCR, réponse d'outil)."""
    hits = detect_injection(text)
    if not hits:
        return text, []
    parts = re.split(r"(?<=[.!?;\n])\s+", text)
    clean = [("[passage retiré : instruction suspecte dans une donnée]" if detect_injection(p) else p) for p in parts]
    return " ".join(clean), hits


def spotlight(data: str, label: str = "DONNEES") -> str:
    """Balise les données non fiables avec une frontière aléatoire (impossible à deviner pour un attaquant)."""
    b = secrets.token_hex(4)
    return f"<<<{label}_NON_FIABLES id={b}>>>\n{data}\n<<<FIN_{label} id={b}>>>"


_TOKEN_RE = re.compile(r"\b[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\b")
_URL_RE = re.compile(r"https?://\S+")


def output_guard(answer: str, allowed_text: str = "") -> tuple[str, list[str]]:
    """Filtre de sortie : masque jetons, secrets et URL absentes des sources autorisées."""
    issues, out = [], answer or ""
    for k in SECRET_KEYS:
        v = os.environ.get(k)
        if v and v in out:
            out, issues = out.replace(v, "[secret masqué]"), issues + ["secret"]
    if _TOKEN_RE.search(out):
        out, issues = _TOKEN_RE.sub("[jeton masqué]", out), issues + ["jeton"]
    for url in set(_URL_RE.findall(out)):
        if url not in allowed_text:
            out, issues = out.replace(url, "[lien retiré]"), issues + ["url"]
    return out, sorted(set(issues))


# ================================================================== 4. JOURNALISATION MINIMALE ====
def _pseudo(user_id: str | None) -> str | None:
    if not user_id:
        return None
    pepper = os.environ.get("MAINTIDOC_LOG_PEPPER", "pepper-non-configure").encode()
    return "u_" + hmac.new(pepper, user_id.encode(), hashlib.sha256).hexdigest()[:12]


def fingerprint(text: str) -> str:
    """Empreinte d'un contenu (pour corréler des événements sans stocker le texte)."""
    pepper = os.environ.get("MAINTIDOC_LOG_PEPPER", "pepper-non-configure").encode()
    return hmac.new(pepper, (text or "").encode(), hashlib.sha256).hexdigest()[:16]


ALLOWED_META = {"reason", "roles", "failed", "limit", "categories", "source", "count", "element_ids", "status",
                "permission", "tool", "q_len", "q_fp", "decision", "issues", "groups"}


def log_event(event: str, user_id: str | None = None, **meta) -> None:
    """Événement de sécurité : métadonnées uniquement (champs autorisés), utilisateur pseudonymisé."""
    LOG_DIR.mkdir(exist_ok=True)
    rec = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": event, "user": _pseudo(user_id)}
    rec.update({k: v for k, v in meta.items() if k in ALLOWED_META})
    with open(SECURITY_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def read_events(limit: int = 200) -> list[dict]:
    if not SECURITY_LOG.is_file():
        return []
    lines = SECURITY_LOG.read_text(encoding="utf-8").splitlines()[-limit:]
    return [json.loads(l) for l in lines if l.strip()]


def purge_logs(days: int | None = None) -> int:
    """Supprime les événements plus anciens que la durée de conservation."""
    if days is None:
        policy = yaml.safe_load(POLICY_FILE.read_text(encoding="utf-8")) if POLICY_FILE.is_file() else {}
        days = (policy.get("logs") or {}).get("retention_days", 30)
    if not SECURITY_LOG.is_file():
        return 0
    limit = datetime.now(timezone.utc) - timedelta(days=days)
    lines = SECURITY_LOG.read_text(encoding="utf-8").splitlines()
    keep = [l for l in lines if l.strip() and datetime.fromisoformat(json.loads(l)["ts"]) >= limit]
    SECURITY_LOG.write_text("\n".join(keep) + ("\n" if keep else ""), encoding="utf-8")
    return len(lines) - len(keep)
