# 🔭 AstroCrew — MaintiDoc Astro (v2)

**Assistant multimodal et agentique d'astronomie.** Il répond aux questions en français et en anglais à partir de
**25 documents** (ESO, ESA/Hubble, UAI, NASA) contenant du texte, des tableaux et des images. Il **cite ses
sources** et **s'abstient** (« Je ne sais pas ») quand la réponse n'est pas dans le corpus.

> Projet d'IA générative (visuel et textuel), 5ᵉ année ingénieur, réalisé par **Samia Jrida**.

---

## ✨ Fonctionnalités

- **Orchestrateur + sous-agents** (LangGraph) : agents documentaire, visuel, services et admin.
- **Recherche hybride** : BGE-M3 (dense) + BM25 (creux), fusionnés par RRF, puis un **reranker fine-tuné**.
- **Multimodal** : recherche d'images par texte ou par photo (CLIP) ; les images sont lues par **OCR** (RapidOCR).
- **Serveur MCP officiel** : SDK `mcp`, API bas niveau, **pas FastMCP**, transport Streamable HTTP.
- **Validation humaine** obligatoire avant toute action (jeton d'approbation signé) et **règle des quatre yeux**.
- **Traces LangSmith** de chaque agent et de chaque appel d'outil.
- **Interface Gradio** (web) et **bot Telegram** (texte, voix, photo) avec un **avatar vidéo** qui répond.
- **3 rôles** : apprenant, formateur, admin.

---

## 🧠 Architecture

```
 Gradio (web)          Telegram (texte / voix / photo → avatar vidéo)
      │                        │  faster-whisper : voix → texte
      └───────────┬────────────┘
                  ▼
           ┌──────────────┐  jeton de session, quota 60/h, longueur, injection de prompt
           │    garde     │
           └──────┬───────┘
                  ▼
           ┌──────────────┐  règles explicites, puis le modèle si c'est ambigu (JSON)
           │ orchestrateur│
           └─┬───┬───┬───┬┘
             │   │   │   └──► agent_admin         audit MCP, contrôles de sécurité, statistiques
             │   │   └──────► agent_services      sous-graphe MCP : catalogue, suivi, demande + APPROBATION HUMAINE
             │   └──────────► agent_visuel        CLIP texte→image, photo→image
             └──────────────► agent_documentaire  sous-graphe : rechercher → rédiger → vérifier
                  ▼                                → extraire / traduire / s'abstenir → finaliser
           ┌───────────────┐  filtre de sortie, journal pseudonymisé
           │controle_sortie│
           └───────────────┘

 agent_services / agent_admin ──HTTP──► astro_mcp_server.py (:8765/mcp) ──► SQLite : objets, demandes, audit
                                        contrôle d'accès à CHAQUE appel
```

| Brique | Choix |
|---|---|
| Modèle de génération | `qwen3-vl:4b-instruct` (GPU) ou `qwen2.5:1.5b-instruct` (processeur), servi par **Ollama** et appelé via **LangChain** (`ChatOllama`) |
| Embeddings | BGE-M3 (texte, 1024 dimensions) · CLIP (images, 512 dimensions) |
| Base vectorielle | **Qdrant** local : collections `astro_text` (dense + BM25, RRF) et `astro_visual` |
| Reranker | `mmarco-mMiniLMv2-L12-H384`, **fine-tuné** sur le corpus |
| Orchestration | **LangGraph** (`StateGraph`, `interrupt` / `Command(resume)`, checkpoint) |
| Observabilité | **LangSmith** (projet `maintidoc-astro`) |
| Voix et avatar | faster-whisper · edge-tts · OpenCV |

---

## 🎫 Les 7 tickets

| # | Ticket | Réalisation | Fichiers | Notebook |
|---|---|---|---|---|
| 1 | Stockage vectoriel | Extraction des 25 PDF, OCR des images, index Qdrant hybride, **filtre d'accès dans Qdrant** | `maintidoc_corpus.py`, `maintidoc_index.py` | 02 |
| 2 | Recherche | Hybride RRF + reranker + sélection des preuves + seuil d'abstention | `astro_retrieval.py` | 03 |
| 3 | Orchestration LangGraph | Orchestrateur + sous-agents, état partagé `AgentState`, approbation humaine | `astro_agents.py` | 04 |
| 4 | MCP | Serveur MCP officiel bas niveau, 5 outils, client HTTP tracé dans LangSmith | `astro_mcp_server.py`, `astro_mcp_client.py`, `mcp_security.py` | 05 |
| 5 | Sécurité | scrypt, jetons HMAC, RBAC, quatre yeux, anti-injection, filtre de sortie, journaux pseudonymisés | `astro_security.py`, `maintidoc_security.py`, `security/rbac_astro.yaml` | 06 |
| 6 | Évaluation + fine-tuning | 25 questions de référence, expérience LangSmith, **fine-tuning complet du reranker** | `astro_eval.py`, `eval/astro_gold.jsonl`, `astro_finetune.py` | 07 |
| 7 | Déploiement | Colab (lien Gradio) + bot Telegram ; serveur : Docker Compose | `astro_app.py`, `astro_telegram.py`, `astro_avatar.py`, `serve.py`, `deploy/` | 08 |

### Outils MCP (`astro_mcp_server.py`)

| Outil | Rôle | Permission |
|---|---|---|
| `catalogue_objet` | fiche d'un objet céleste (M100, SN 1987A, NGC 6543…) | `catalogue:read` |
| `lister_demandes` | suivi des demandes | `demandes:read` / `demandes:read_own` |
| `creer_demande` | crée une demande **après approbation humaine** du contenu exact | `demande:create` |
| `decider_demande` | accepter ou refuser une demande (jamais la sienne) | `demande:decide` |
| `journal_audit` | journal de tous les appels | `audit:read` |

---

## 📊 Résultats (notebook 07)

| Mesure | Résultat |
|---|---|
| Reranker : MRR | **0,916 → 0,965** après fine-tuning |
| Reranker : précision au rang 1 (P@1) | **0,857 → 0,933** |
| Statut de réponse correct | 100 % |
| Routage vers le bon agent | 100 % |
| Bon document retrouvé | 93 % |
| Fuites (corrigés vus par un apprenant) | **0** |
| Contrôles de sécurité (notebook 06) | 8 / 8 ✅ |

---

## 👥 Rôles

| Rôle | Documents accessibles | Peut | Ne peut pas |
|---|---|---|---|
| **apprenant** | cours, exercices, missions | poser des questions, chercher des images, consulter le catalogue, créer une demande, suivre ses demandes | voir les corrigés, décider |
| **formateur** | + **enseignants** (corrigés) | tout ce que fait l'apprenant + décider des demandes | décider de **sa propre** demande |
| **admin** | cours, exercices, missions | audit, sécurité, comptes, statistiques, évaluation | voir les corrigés, décider (séparation des tâches) |

---

## 📁 Structure du dépôt

```
├── astro_agents.py              # ⭐ les agents : graphe LangGraph complet
├── astro_retrieval.py           # recherche hybride + reranker + abstention
├── astro_mcp_server.py          # serveur MCP (5 outils, SQLite)
├── astro_mcp_client.py          # client MCP utilisé par les agents (@traceable)
├── astro_security.py            # comptes, rôles, quotas, approbations
├── astro_eval.py                # évaluation + expérience LangSmith
├── astro_finetune.py            # fine-tuning du reranker
├── astro_app.py                 # interface Gradio
├── astro_telegram.py            # bot Telegram
├── astro_avatar.py              # vidéo de l'avatar + voix
├── maintidoc_corpus.py          # téléchargement et contrôle des 25 PDF
├── maintidoc_index.py           # extraction, OCR, index Qdrant
├── maintidoc_security.py        # secrets, anti-injection, filtre de sortie, journal
├── maintidoc_colab.py           # configuration Colab (Drive, secrets, LangSmith, Ollama)
├── mcp_security.py              # jetons signés HMAC
├── serve.py                     # point d'entrée « serveur »
├── build_notebooks_presentation.py  # génère les notebooks de présentation
├── notebooks_presentation/      # 00 → 08 : un notebook par partie
├── corpus/manifeste.csv         # les 25 documents (source, licence)
├── eval/astro_gold.jsonl        # les 25 questions de référence
├── security/rbac_astro.yaml     # politique d'accès (source unique)
├── deploy/                      # Dockerfile + docker-compose.yml
├── assets/                      # logo, détecteur de visage de l'avatar
└── requirements.txt
```

---

## 🚀 Lancer le projet

### Sur Google Colab (recommandé)

1. **Exécution → Modifier le type d'exécution → GPU T4.**
2. Dans les **Secrets Colab 🔑**, ajoute les secrets suivants et active « Accès au notebook » pour chacun :
   - `GITHUB_REPO`, `GITHUB_TOKEN` ;
   - `MAINTIDOC_MCP_SECRET`, `MAINTIDOC_LOG_PEPPER`, `MAINTIDOC_DEMO_PASSWORD` ;
   - en option : `LANGSMITH_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_IDS`.
3. Ouvre les notebooks de `notebooks_presentation/` **dans l'ordre**. La cellule CONFIG de chaque notebook monte
   Drive, récupère le code et installe les dépendances.

| Notebook | Contenu |
|---|---|
| `00_installation_locale` | installation sur un PC (optionnel) |
| `01_corpus_25_documents` | les 25 documents |
| `02_ticket1_stockage_vectoriel` | indexation (une seule fois, résultat gardé sur Drive) |
| `03_ticket2_recherche_hybride` | recherche |
| `04_ticket3_orchestration_langgraph` | agents et graphe |
| `05_ticket4_serveur_mcp` | serveur MCP et preuve JSON-RPC |
| `06_ticket5_securite` | contrôles de sécurité |
| `07_ticket6_evaluation_finetuning` | évaluation et fine-tuning |
| `08_ticket7_deploiement_interface_telegram` | interface Gradio + bot Telegram |

### Sur un serveur (Docker)

```bash
# créer deploy/.env avec MAINTIDOC_MCP_SECRET, MAINTIDOC_LOG_PEPPER, MAINTIDOC_DEMO_PASSWORD (jamais dans Git)
docker compose -f deploy/docker-compose.yml up -d
# services : ollama · mcp (:8765) · app Gradio (:7860, derrière un proxy HTTPS)
```

Ou à la main :
```bash
pip install -r requirements.txt
python astro_mcp_server.py --port 8765     # terminal 1
python serve.py                            # terminal 2 : agents + Gradio (+ Telegram si configuré)
```

---

## 🔐 Sécurité

- **Aucun secret dans le dépôt.** Les secrets vivent dans `.env` ou dans les Secrets Colab. Le `.gitignore` exclut
  `.env`, les bases de données, les journaux, les PDF et `qdrant_storage/`.
- **Mots de passe** hachés avec scrypt et un sel ; verrouillage après 5 échecs.
- **Sessions** par jeton HMAC à durée limitée, vérifié par la garde **et** par le serveur MCP à chaque appel.
- **RBAC** : les corrigés sont filtrés **dans Qdrant** ; un apprenant ne peut pas les recevoir.
- **Aucune action sans validation humaine** : le jeton d'approbation est lié au contenu exact de la demande, et
  le modèle ne peut pas le fabriquer.
- **Anti-injection** (questions, documents, sorties d'outils) et **filtre de sortie**.
- **Journaux pseudonymisés** : identifiants hachés avec un poivre secret.

---

## ⚠️ Limites

- Un bot Telegram ne peut pas prendre un appel vidéo en direct : l'avatar répond par des **bulles vidéo**.
- Le petit modèle peut mal rédiger. La vérification rejette alors les phrases non soutenues par les sources et
  bascule sur une réponse extractive citée.
- Le fine-tuning LoRA du modèle de langage a été étudié puis écarté : il exige un GPU, la conversion vers Ollama
  est fragile et le gain est faible. Seul le reranker est fine-tuné.
- Le catalogue MCP contient des valeurs indicatives de démonstration. Les valeurs précises viennent des documents
  cités.

---

## 📚 Corpus et licences

25 documents publics, listés avec leur source et leur licence dans `corpus/manifeste.csv` : ESO, ESA/Hubble, UAI
(CC BY 4.0) et NASA (domaine public). Les PDF eux-mêmes ne sont pas versionnés : ils sont téléchargés par
`maintidoc_corpus.py`.

## 🤖 Transparence sur l'usage de l'IA

Ce projet a été réalisé avec l'aide d'assistants d'IA générative, sous la direction et le contrôle de l'autrice.
L'audit LLMographie classe le projet en **label C : co-production humain–IA**.
