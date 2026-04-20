---
title: "Projet 3 - Chatbot e-commerce (Agentic RAG)"
author: "INDIAShop - equipe projet"
date: "2026"
toc: true
numbersections: true
---

# Resume executif

Ce projet livre un **chatbot de support client operationnel** pour un site marchand
fictif, _INDIAShop_. Il repond aux questions des clients sur leurs **commandes**, la
**livraison**, le **paiement** et les **retours**, en combinant :

- un **RAG metier** sur les FAQ, CGV et politiques internes indexees dans **Pinecone**
  (vector DB serverless managee),
- du **stockage objet MinIO** pour (1) la version canonique des documents KB et
  (2) les pieces jointes clients attachees aux tickets de support,
- un **agent LangGraph** implementant explicitement la boucle ReAct
  (StateGraph + ToolNode + `tools_condition`),
- une **API de suivi de commandes** (FastAPI + SQLite) interrogee par l'agent
  via des outils `@tool` LangChain,
- un **LLM** Groq (`llama-3.3-70b-versatile`) pour le raisonnement et la
  generation,
- une **interface web Streamlit** bilingue FR/EN avec trace des outils et un
  `file_uploader` qui pousse les pieces jointes vers MinIO,
- un **deploiement Docker Compose** multi-services, healthchecks et volumes
  persistants.

Livrables :
1. Chatbot operationnel -- `docker compose up --build` puis <http://localhost:8501>
2. Cas de test clients -- [tests/test_cases.md](../tests/test_cases.md)
3. Le present rapport

# Contexte et objectifs

Un site marchand recoit des volumes importants de sollicitations repetitives
(suivi, retour, litige). Automatiser ce premier niveau de support permet :

- de liberer les conseillers pour les cas complexes,
- d'offrir une **disponibilite 24/7** et des reponses instantanees,
- d'assurer la **coherence** du discours (politiques internes toujours a jour),
- de reduire le cout moyen d'un ticket.

Le chatbot couvre les 4 categories definies dans le cahier des charges :
Commandes & Suivi, Livraison & Expedition, Paiement & Facturation, Retours &
Remboursements -- plus un scenario transverse de **litige avec piece jointe**
(photo du produit endommage, facture).

# Architecture

## Vue d'ensemble

```
+-----------+                       +------------------+
| Browser   |---- 8501 ----------- >|  Streamlit UI    |
+-----------+                       |  chat + uploader |
                                    +---+----------+---+
                                        |          | multipart
                             invoke     |          |
                                        v          v
                              +---------+-+      +-+----------------+
                              | LangGraph |      |  FastAPI Orders  |
                              | ReAct     |      |  API + DB        |
                              | (ChatGroq)|      |                  |
                              +--+--+-----+      +----+-------+-----+
              search_knowledge_base|  |order_*/open_ticket    |
                                   v  v                       |
                              +----+--+-+                     |
                              | Pinecone|                     |
                              |(Serverless)                   |
                              +---------+                     |
                                                              |
                        +-----------------------+             |
                        |      MinIO (S3)       |<------------+
                        |  knowledge-base/      |  put/get objects
                        |  ticket-attachments/  |
                        +-----------+-----------+
                                    ^
                                    | mc mirror (minio-init one-shot)
                             data/knowledge_base/*.md
```

## Services Docker

| Service      | Image / build              | Port(s)      | Role                                  |
|--------------|----------------------------|--------------|---------------------------------------|
| `minio`      | `minio/minio`              | 9000 / 9001  | Object storage + console              |
| `minio-init` | `minio/mc`                 | -            | One-shot : cree les buckets + mirror KB |
| `orders-api` | build `services/orders_api`| 8080         | FastAPI + SQLite + MinIO SDK          |
| `chatbot`    | build `services/chatbot`   | 8501         | Streamlit + LangGraph + Pinecone SDK  |

## Choix techniques et justification

| Composant            | Choix                                              | Justification                                                       |
|----------------------|----------------------------------------------------|---------------------------------------------------------------------|
| LLM                  | Groq -- `llama-3.3-70b-versatile`                  | Free tier genereux, tool-calling natif, multilingue, latence faible |
| Framework agent      | **LangGraph StateGraph** + LangChain `@tool`       | ReAct explicite, introspection facile, integration tool-calling  |
| Embeddings           | `paraphrase-multilingual-MiniLM-L12-v2`            | Multilingue (FR/EN), local, gratuit, 384 dim                        |
| Vector store         | **Pinecone Serverless** (cosine, AWS us-east-1)    | Managed, sans infra a operer, idempotent creation via SDK           |
| Object storage       | **MinIO** (S3-compatible)                          | Open source, console Web, demo representative d'une archi S3        |
| API metier           | FastAPI + SQLAlchemy + SQLite                      | Leger, rapide a demarrer, docs OpenAPI auto-generees                |
| UI                   | Streamlit                                          | Prototype rapide, `chat_message`, `file_uploader` natifs            |
| Orchestration        | docker-compose (profils / depends_on)              | Demarrage en une commande, healthchecks, volumes persistants        |

# RAG metier (Pinecone)

## Sources (dans MinIO, bucket `knowledge-base`)

Cinq documents markdown versionnes dans `data/knowledge_base/` et **mirror**
vers MinIO par le job `minio-init` a chaque `docker compose up` :

| Fichier         | Contenu                                                     |
|-----------------|-------------------------------------------------------------|
| `faq.md`        | FAQ par theme (commandes, livraison, paiement, retours)     |
| `cgv.md`        | Conditions Generales de Vente (11 articles)                 |
| `shipping.md`   | Politique de livraison : zones, frais, modes, incidents     |
| `returns.md`    | Retours, echanges, remboursements                           |
| `payment.md`    | Moyens de paiement, securite, litiges, codes promo          |

Stocker les documents dans MinIO modelise la realite d'une equipe
contenu/legal : la KB est un *artifact* independant du code applicatif,
versionnable dans un bucket, observable via console Web, remplacable sans
redeployer l'image.

## Indexation (MinIO -> Pinecone)

`services/chatbot/app/ingestion/ingest.py` au demarrage :

1. Liste et telecharge les `*.md` depuis `MINIO_KB_BUCKET` (avec fallback
   sur le repertoire monte en cas d'indisponibilite de MinIO).
2. Chunke chaque document sur les titres `##` (sections semantiquement
   coherentes, 100-600 tokens typiquement).
3. Embed via SentenceTransformer local (384 dim, batch 64).
4. `upsert` dans Pinecone (index `ecommerce-kb`, cree a la volee si absent).
5. **Idempotent** : si `describe_index_stats().total_vector_count >= nb de
   chunks`, l'ingestion est sautee. Un flag `force=True` permet de forcer la
   reingestion.

## Recherche

L'outil `search_knowledge_base(query, k)` :
- embed la requete,
- appelle `index.query(vector=..., top_k=k, include_metadata=True)`,
- reconstruit des `RetrievedChunk` (`text`, `source`, `section`, `score`),
- renvoie au LLM des passages **formattes avec citation
  `[source - section]`** pour que la reponse reste verifiable.

# Agent LangGraph (le coeur du systeme)

## Pourquoi LangGraph ?

Une simple boucle `while tool_calls: ...` cache la topologie du raisonnement.
LangGraph reifie cette topologie en **graphe** : chaque noeud est une etape
nommee et chaque arete une decision -- ideal pour debugger, etendre et
expliquer le systeme.

## Graphe

```
             START
               |
               v
          +---------+
          |  agent  |   (ChatGroq bind_tools)
          +----+----+
               |
               v
          tool_calls ?
          /         \
       yes           no
        |             |
        v             v
    +-------+       (END)
    | tools |  <-- langgraph.prebuilt.ToolNode
    +---+---+
        |
        +-------> agent (back edge)
```

- **State** : `MessagesState` (liste de messages LangChain).
- **Noeud `agent`** : `ChatGroq(...).bind_tools([search_knowledge_base,
  get_order, get_order_tracking, cancel_order, open_support_ticket]).invoke`.
- **Noeud `tools`** : `ToolNode(ALL_TOOLS)` execute les tool-calls et rattache
  les resultats comme `ToolMessage`s au state.
- **Condition** : `tools_condition` (built-in) route vers `tools` s'il y a des
  `tool_calls` dans le dernier `AIMessage`, sinon vers `END`.
- **Recursion limit** : `AGENT_MAX_ITERATIONS * 2 + 2`, plafonnant
  concretement l'agent a 5 sequences agent/tools.
- **Streaming** : `graph.stream(..., stream_mode="updates")` est consomme
  par l'agent wrapper qui re-emet des evenements
  (`ToolCallEvent` / `AssistantMessageEvent` / `AgentErrorEvent`) que le
  Streamlit rend dans son _trace panel_.

## Outils (`@tool` LangChain)

| Outil                     | Cible                           | Usage principal                                    |
|---------------------------|---------------------------------|----------------------------------------------------|
| `search_knowledge_base`   | Pinecone                        | Toute question de politique ou procedure           |
| `get_order`               | FastAPI `/orders/{id}`          | Detail commande, items, statut ligne par ligne     |
| `get_order_tracking`      | FastAPI `/orders/{id}/tracking` | Suivi logistique (carrier, ETA, URL)               |
| `cancel_order`            | FastAPI `/orders/{id}/cancel`   | Annulation si eligible (sinon 409)                 |
| `open_support_ticket`     | FastAPI `/tickets`              | Escalade vers humain ; renvoie `ticket_id`         |

Chaque outil retourne un dict structure `{ok, data}` ou `{ok:false,
error_type, message}` : les erreurs deviennent des `ToolMessage`s que le
modele peut reformuler poliment au lieu de crasher la conversation.

## Gestion des erreurs Groq

Le driver de l'agent mappe `AuthenticationError`, `RateLimitError`,
`APIConnectionError`, `APIError` et toute exception residuelle vers un
`AgentErrorEvent(kind=...)`. La sidebar Streamlit detecte en amont une cle
`gsk_replace_me` ou absente pour donner un feedback immediat avant meme le
premier appel.

# Stockage objet (MinIO) et pieces jointes

## Buckets

| Bucket                | Contenu                                                        |
|-----------------------|----------------------------------------------------------------|
| `knowledge-base`      | Markdown mirror de `data/knowledge_base/` (mis a jour a chaque demarrage) |
| `ticket-attachments`  | Uploads clients, convention `tickets/{ticket_id}/{uuid}_{nom}` |

## API cote Orders

Nouvelles routes sur le FastAPI :

- `POST /tickets/{ticket_id}/attachments` (multipart) -- upload jusqu'a 10 Mo,
  content-type preserve, metadata persistee dans la table `attachments`.
- `GET /tickets/{ticket_id}/attachments` -- liste les pieces avec une URL
  **presignee** valide 1 h. L'URL est reecrite depuis `MINIO_ENDPOINT`
  (interne) vers `MINIO_PUBLIC_ENDPOINT` (navigateur) pour rester cliquable.

## Integration UI

Apres chaque tour d'agent, le Streamlit inspecte les tool-calls. Si un
`open_support_ticket` a renvoye un `ticket_id`, l'UI rend un
`st.file_uploader` sous la reponse : l'utilisateur peut alors envoyer sa
photo / facture, qui est POSTee a l'Orders API puis stockee dans MinIO.
Aucun outil LLM supplementaire n'est necessaire : c'est un **protocole
cote client** qui respecte la separation agent / UI.

# Prompt engineering

Le _system prompt_ (`services/chatbot/app/agent/prompts.py`) structure le
comportement sur 5 axes :

1. **Persona** : "Lea, assistante support INDIAShop", ton professionnel,
   empathique, vouvoiement en FR, phrases courtes.
2. **Langue** : detection automatique et reponse dans la langue du client.
3. **Regles d'outils** : obligation d'appeler `search_knowledge_base` pour
   toute question de politique, `get_order` avant toute reponse contenant
   un numero de commande, enchainement `get_order` -> `open_support_ticket`
   pour les litiges.
4. **Raisonnement agentique** : autorise plusieurs tool-calls par tour,
   avec arret des que la reponse est etayee.
5. **Securite** : refus de divulguer des donnees d'autres clients, pas
   d'invention de politiques / numeros, resistance aux injections de prompt.

Apres chaque action notable (ticket cree, annulation, retard detecte), le
modele doit fournir **une etape actionnable** (lien, numero de ticket,
procedure).

# Interface web

- Streamlit `st.chat_message` + `st.chat_input` pour une UX chat native.
- **Trace panel** (`st.expander`) par message assistant : nom de l'outil,
  arguments JSON, resultat brut -- indispensable pour la demo et le debug.
- **Uploader lie au ticket** : s'affiche automatiquement sous la reponse
  quand l'agent a ouvert un ticket. Support multi-fichiers, types
  `png/jpg/jpeg/pdf/txt/webp`, cap 10 Mo par fichier.
- **Sidebar** :
  - nombre de chunks indexes dans Pinecone (preuve que le RAG est actif),
  - liens directs vers la console MinIO, la docs de l'Orders API, et le
    nom de l'index Pinecone,
  - validations pre-chat des cles Groq / Pinecone,
  - liste des commandes de demo pour faciliter les tests,
  - bouton "Nouvelle conversation".

# Deploiement Docker Compose & DevOps

## Principes appliques

- **Multi-container** : un service = une responsabilite.
- **Images legeres** : `python:3.12-slim`, installations minimales,
  `.dockerignore` aggressif.
- **Utilisateur non-root** dans les images applicatives.
- **Healthchecks** : MinIO (`/minio/health/live`), Orders API (`/health`),
  Streamlit (`/_stcore/health`).
- **Depends_on avec conditions** :
  - `minio-init` : `service_healthy` (MinIO),
  - `orders-api` : `service_healthy` (MinIO) pour les uploads,
  - `chatbot` : `service_healthy` (Orders API + MinIO) **et**
    `service_completed_successfully` (minio-init) -- garantit que la KB est
    deja dans MinIO avant l'ingestion.
- **Volumes nommes** : `minio-data`, `orders-data`, `hf-cache`.
- **Reseau dedie** (`ecom-net`) ; seuls MinIO, Orders API et Streamlit
  publient des ports host.
- **Configuration par variables** : `.env.example` versionne, `.env` ignore.
- **Idempotence** : ingestion Pinecone, seed SQLite, creation des buckets,
  creation de l'index.

## Commandes usuelles

```bash
# Build + up
docker compose up --build

# Logs d'un service
docker compose logs -f chatbot

# Tests unitaires Orders API
docker compose run --rm orders-api pytest -q

# Stop + clean volumes (reset total, incluant MinIO)
docker compose down -v
```

## Extensions production (hors-scope)

- Remplacer SQLite par Postgres managee.
- Remplacer Streamlit par une UI React + FastAPI gateway pour du multi-tenant.
- Reverse-proxy TLS (Traefik / Nginx) devant MinIO, Streamlit et l'Orders API.
- Secret manager (Vault, AWS Secrets Manager) pour `GROQ_API_KEY` et
  `PINECONE_API_KEY`.
- Observabilite : OpenTelemetry tracing sur chaque tool-call + token usage.
- CI declenchee par modification de `data/knowledge_base/` pour pousser
  automatiquement dans MinIO et reindexer Pinecone.

# Evaluation

## Methode

[tests/test_cases.md](../tests/test_cases.md) definit **>= 25 scenarios**
de test manuels sur les 4 categories, incluant :

- les 5 questions simples de chaque categorie (cahier des charges),
- les 3 questions complexes de chaque categorie (livraison partielle,
  litige, fusion de commandes, absence, colis chez voisin, retard, double
  prelevement, code promo, changement de moyen de paiement),
- 2 scenarios bilingues,
- 4 scenarios de robustesse (commande inexistante, hors perimetre, demande
  de PII, injection de prompt),
- un scenario **piece jointe** : ticket litige livraison + upload photo.

## Tests automatises

`services/orders_api/tests/test_orders.py` couvre :
- recuperation d'une commande, livraison partielle (statuts par item),
  tracking, annulation reussie / refusee,
- creation de ticket valide / rejete (commande inexistante).

## Resultats observes

- **Precision du RAG** : les questions de politique citent systematiquement
  la bonne source grace au format `[source - section]` renvoye par
  `search_knowledge_base`.
- **Cas complexes** : le graphe enchaine correctement `get_order` puis
  `open_support_ticket` pour les commandes 12347 (livree non recue) et
  12348 (double prelevement), et communique le `ticket_id`.
- **Pieces jointes** : apres `open_support_ticket`, l'uploader apparait et
  les fichiers sont bien visibles dans la console MinIO (chemin
  `tickets/{id}/...`).
- **Bilingue** : la reponse respecte la langue du client sur l'ensemble des
  scenarios.
- **Robustesse** : refus propre des demandes hors-perimetre ou de PII, et
  degradation gracieuse si Groq renvoie `AuthenticationError` / `RateLimitError`.

# Limites et pistes d'amelioration

- **Memoire long terme** : la conversation est limitee a la session
  Streamlit. Une base de sessions dediee (Redis, Postgres) serait
  necessaire en production.
- **Evaluation automatique** : ajouter une suite LLM-as-a-judge sur les
  scenarios de `test_cases.md`.
- **Garde-fous** : ajouter un _guardrail_ de sortie (Presidio / Llama Guard)
  pour filtrer toute PII avant affichage.
- **Pipeline KB** : CI declenchee par un commit sur
  `data/knowledge_base/` pour `mc mirror` vers MinIO + reingest Pinecone.
- **Scan antivirus** des uploads MinIO (ClamAV, VirusTotal) avant
  l'exposition au support.
- **Pinecone metadata filtering** : filtrer la recherche par `source` ou
  `section` pour des sous-domaines (ex : recherche uniquement dans la
  politique de retour).

# Conclusion

Le projet demontre, sur une stack open-source/cloud-managee containerisee,
la faisabilite d'un agent conversationnel combinant :
- **RAG Pinecone** sur des documents stockes dans MinIO,
- **API metiers** interrogees via des outils LangChain,
- **graphe de raisonnement LangGraph** transparent et extensible,
- **stockage objet** pour les pieces jointes, integre a l'UI Streamlit.

La separation claire RAG / API / stockage / UI / orchestration rend le
systeme extensible (nouveaux outils, nouveaux documents, nouveau LLM,
nouveau bucket) sans refactor majeur.

---

_Pour exporter ce rapport en PDF :_ `pandoc docs/report.md -o report.pdf --from markdown --pdf-engine=xelatex`
