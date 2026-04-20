# INDIAShop - Launch-ready E-commerce Agentic RAG Chatbot

Bilingual (FR / EN) customer-support chatbot for a fictional e-commerce site,
built as a **LangGraph ReAct agent** backed by **Pinecone** (vector DB),
**PostgreSQL** (transactional data), **MinIO** (object storage) and a
**FastAPI** orders API, with a **Streamlit** UI and **Groq**
(`openai/gpt-oss-120b`) as the LLM.

INDIAShop is designed to feel like a real storefront: product catalog, rich
cards in chat, email-OTP sign-in, persistent history, PDF invoices and return
labels, feedback collection, Prometheus metrics and an opinionated, branded UI.

## 1. Architecture

```
                                 +----------------------+
                                 |       Browser        |
                                 +----------+-----------+
                                            | :8501
                                 +----------v-----------+
                                 |    Streamlit UI      |
                                 |  login • chat • RMA  |
                                 |  history • feedback  |
                                 +----+-----------+-----+
                                      | invoke    | multipart / JSON
                        +-------------v--+    +---v------------------+
                        | LangGraph Agent|    |   FastAPI Orders API |
                        | (ReAct + 13    |    |  orders / products   |
                        |  tools)        |    |  returns / invoices  |
                        |  ChatGroq      |    |  auth / conversations|
                        +----+-----+-----+    +----+-----+-----+-----+
       tools.search_kb       |     | tools.* (13)   |     |     |
                             v     v                v     v     v
                     +-------+--+  +-----------+  +---+---+  +--+-------+
                     | Pinecone |  | Orders API|  | Postgres|  | MinIO   |
                     | (cloud)  |  |  (same ^) |  |  (16)   |  |  (S3)   |
                     +----------+  +-----------+  +---------+  +---------+
                                                                   ^
                                                                   | invoices/
                                                                   | return-labels/
                                                                   | ticket-attachments/
                                                                   | knowledge-base/
```

Highlights:

- **Agent backbone**: compiled `StateGraph` (agent node + `ToolNode` +
  `tools_condition`) with `ChatGroq` streaming, singleton graph + LLM, bounded
  history trimming and structured error mapping.
- **RAG**: local multilingual SBERT embeddings
  (`paraphrase-multilingual-MiniLM-L12-v2`, 384-dim) upserted to **Pinecone
  serverless** (cosine, AWS us-east-1 by default).
- **PostgreSQL** persists orders, shipments, items, tickets, attachments,
  products, returns, conversations, messages, feedback, users and OTP codes.
- **MinIO** serves four buckets:
  `knowledge-base/`, `ticket-attachments/`, `invoices/`, `return-labels/`.
- **Auth**: email-OTP -> JWT (`/auth/request-otp` + `/auth/verify-otp`), with
  `slowapi` rate-limiting (10/min on `/auth/*`, 60/min default).
- **Observability**: Prometheus `/metrics`, `structlog` JSON logs, DB
  healthcheck in `/health`.
- **Modern UI**: branded INDIAShop header, rich product / order / tracking /
  invoice / return cards, suggestion chips, typing indicator, thumbs feedback,
  copy-answer, sidebar login, persisted conversation history, FR/EN i18n.

See [`docs/report.md`](docs/report.md) for the full design write-up.

## 2. Quick start

### Prerequisites

- Docker 24+ and Docker Compose plugin
- A free **Groq** API key - <https://console.groq.com/keys>
- A free **Pinecone** API key (serverless) - <https://app.pinecone.io>

### Configure

```bash
cp .env.example .env
# edit .env and set at least:
#   GROQ_API_KEY=gsk_...
#   PINECONE_API_KEY=pcsk_...
#   JWT_SECRET=$(openssl rand -hex 32)        # for production
#   OTP_DEV_MODE=true                          # returns OTP in the HTTP response
```

Defaults keep MinIO and Postgres running locally with demo credentials —
**do not** use them in production.

### Run

```bash
docker compose up --build
```

First boot takes ~2-3 minutes (pulling the SBERT model, creating the Pinecone
index, seeding Postgres with 10 orders + 20 products).

| Service           | URL                                          | Purpose                         |
|-------------------|----------------------------------------------|---------------------------------|
| Streamlit chat    | <http://localhost:8501>                      | Talk to the bot                 |
| Orders API docs   | <http://localhost:8080/docs>                 | Swagger / OpenAPI               |
| Orders API metrics| <http://localhost:8080/metrics>              | Prometheus scrape target        |
| MinIO console     | <http://localhost:9001>                      | Browse buckets (`minioadmin`)   |
| Postgres          | `localhost:5432` (`indiashop`/`indiashop`)   | orders/products/conversations   |

## 3. Demo flow (email-OTP sign-in)

1. Open <http://localhost:8501>.
2. In the sidebar, enter any email and click **Recevoir le code**.
3. With `OTP_DEV_MODE=true`, the 6-digit code is shown both in the sidebar and
   in the `orders-api` container logs.
4. Enter the code and click **Valider** -> you're signed in and a JWT is
   stored in session state.
5. The agent now knows your email and can call `list_my_orders`, fetch your
   `/customers/{email}/orders`, and every turn is persisted to a new
   conversation that appears in the sidebar on the next login.
6. Sign out and back in: your past conversations reload on click.

## 4. Agent tools

| Tool                       | Purpose                                                                     |
|----------------------------|-----------------------------------------------------------------------------|
| `search_knowledge_base`    | Pinecone RAG over FAQ / CGV / shipping / returns / payment.                |
| `get_order`                | Fetch an order (items with per-item statuses + shipments).                  |
| `get_order_tracking`       | Carrier, tracking number, ETA, delivery note per shipment.                  |
| `cancel_order`             | Cancel if `en_attente` / `paiement_valide`; 409 otherwise.                  |
| `open_support_ticket`      | Create ticket + expose the attachment uploader in the UI.                   |
| `search_products`          | Full-text + category + price + in-stock filters on the catalog.             |
| `get_product`              | Product detail by SKU.                                                      |
| `recommend_products`       | Content-based same-category recs (rating + stock).                          |
| `list_my_orders`           | Signed-in user's order history (requires JWT).                              |
| `change_shipping_address`  | Edit shipping address while `en_attente` / `paiement_valide`.               |
| `initiate_return`          | Create an RMA + generate a printable return-label PDF in MinIO.             |
| `get_return_status`        | Current RMA status + presigned label URL.                                   |
| `get_invoice`              | Generate (idempotent) the invoice PDF and return a presigned URL.           |

All tools return `{"ok": True, "data": ...}` or
`{"ok": False, "error_type": ..., "message": ...}` so the LLM never sees a raw
stack trace.

## 5. REST API surface (Orders API)

```
GET  /health                        readiness probe (DB + engine name)
GET  /metrics                       Prometheus metrics

GET  /orders/{id}                   order + items + shipments
GET  /orders/{id}/tracking          shipments overview
POST /orders/{id}/cancel            cancel if allowed
POST /orders/{id}/address           change shipping address
GET  /orders/{id}/invoice           PDF invoice URL (MinIO)

GET  /products                      search (q, category, min/max price, in_stock)
GET  /products/{sku}                product detail
GET  /products/{sku}/recommendations content-based recs

POST /returns                       open an RMA + generate label PDF
GET  /returns/{id}                  RMA status + label URL

POST /tickets                       open a support ticket
GET  /tickets/{id}                  ticket detail
POST /tickets/{id}/attachments      multipart file upload (presigned URL back)
GET  /tickets/{id}/attachments      list attachments

POST /auth/request-otp              generate + store hashed OTP (dev: returned)
POST /auth/verify-otp               consume OTP, return JWT (Bearer)

GET  /customers/{email}/orders      requires JWT; self-only

POST /conversations                 create an empty conversation
GET  /conversations?email=...       list conversations for a user
GET  /conversations/{id}            list messages of a conversation
POST /conversations/{id}/messages   append a message (user/assistant/tool)
POST /feedback                      thumbs-up/down on an assistant message
```

## 6. Project layout

```
.
|-- .github/workflows/ci.yml          # ruff + pytest for both services
|-- data/
|   |-- knowledge_base/               # FR markdown (FAQ, CGV, shipping, returns, payment)
|   +-- seed/products.json            # 20 catalog seed products
|-- docker-compose.yml                # chatbot + orders-api + postgres + minio + minio-init
|-- docs/report.md                    # Architecture write-up
|-- services/
|   |-- chatbot/
|   |   |-- app/agent/                # LangGraph agent, 13 tools, prompts, RAG
|   |   |-- app/api_client/           # Typed Orders API client
|   |   |-- app/ingestion/            # MinIO -> Pinecone ingestion
|   |   |-- app/storage/              # MinIO SDK wrapper
|   |   |-- app/ui/                   # styles, branding, cards, chips, auth, history, feedback, i18n
|   |   |-- app/streamlit_app.py
|   |   +-- tests/test_tools.py       # unit tests for all 13 tools
|   +-- orders_api/
|       |-- app/routers/              # products, returns, invoices, addresses, customers, conversations, auth
|       |-- app/auth.py               # JWT + OTP helpers
|       |-- app/pdf.py                # reportlab invoice + return-label renderers
|       |-- app/logging_setup.py      # structlog
|       |-- app/rate_limit.py         # slowapi limiter singleton
|       |-- seed_orders.json
|       +-- tests/                    # conftest + products + returns/invoice + auth + conversations
+-- pyproject.toml                    # ruff config
```

## 7. Testing

### Orders API

```bash
docker compose run --rm orders-api pytest -q
```

Covers orders, products search/detail/recommendations, returns (eligibility,
label generation), invoices (PDF URL, 404), email-OTP auth (request -> verify,
single-use), JWT-protected customer endpoints (self-only), conversations +
messages + feedback, address change (success / 409 / 404).

### Chatbot tools

```bash
docker compose run --rm chatbot pytest -q tests
```

Runs the offline tool unit tests with a fully mocked Orders API + Pinecone +
SBERT (no network required).

### Manual client scenarios

Run through [`tests/test_cases.md`](tests/test_cases.md) in the UI. Each
scenario indicates the expected tools, response content and fallback.

## 8. Environment variables

| Name                         | Default                                | Purpose                                  |
|------------------------------|----------------------------------------|------------------------------------------|
| `GROQ_API_KEY`               | _required_                             | LLM provider                             |
| `LLM_MODEL`                  | `openai/gpt-oss-120b`                  | Groq model slug                          |
| `EMBEDDING_MODEL`            | `paraphrase-multilingual-MiniLM-L12-v2`| SBERT model                              |
| `PINECONE_API_KEY`           | _required_                             | Vector DB                                |
| `PINECONE_INDEX_NAME`        | `ecommerce-kb`                         | Created on demand                        |
| `DATABASE_URL`               | `postgresql+psycopg://indiashop:...`   | Orders API DB (sqlite OK for tests)      |
| `POSTGRES_DB` / `_USER` / `_PASSWORD` | `indiashop` / `indiashop` / ... | Postgres container config              |
| `JWT_SECRET`                 | `dev-secret-change-me`                 | **Must be rotated in production**        |
| `JWT_ALGORITHM`              | `HS256`                                | JWT signing algorithm                    |
| `JWT_EXPIRES_MIN`            | `10080` (7 days)                       | Access-token lifetime (minutes)          |
| `OTP_EXPIRES_SECONDS`        | `600`                                  | OTP validity window                      |
| `OTP_DEV_MODE`               | `true`                                 | Return OTP in the HTTP response (demo)   |
| `RATE_LIMIT_DEFAULT`         | `60/minute`                            | Global rate limit                        |
| `RATE_LIMIT_AUTH`            | `10/minute`                            | Tighter limit on `/auth/*`               |
| `MINIO_ENDPOINT`             | `minio:9000`                           | S3 endpoint (internal)                   |
| `MINIO_PUBLIC_ENDPOINT`      | `http://localhost:9000`                | Endpoint baked into presigned URLs       |
| `MINIO_KB_BUCKET`            | `knowledge-base`                       | Markdown ingestion source                |
| `MINIO_ATTACHMENTS_BUCKET`   | `ticket-attachments`                   | Customer uploads                         |
| `MINIO_INVOICES_BUCKET`      | `invoices`                             | Generated invoice PDFs                   |
| `MINIO_RETURNS_BUCKET`       | `return-labels`                        | Generated return-label PDFs              |
| `AGENT_MAX_ITERATIONS`       | `5`                                    | Hard cap on ReAct loop iterations        |
| `AGENT_TEMPERATURE`          | `0.2`                                  | LLM temperature                          |
| `RAG_TOP_K`                  | `4`                                    | Passages retrieved per search            |

## 9. Production hardening checklist

- [ ] Set `JWT_SECRET` from a secret manager; rotate periodically.
- [ ] Set `OTP_DEV_MODE=false` and plug a real email/SMS provider into
      `services/orders_api/app/routers/auth.py` (the `logger.info(... code)`
      line is the integration point).
- [ ] Back Postgres with managed storage + backups.
- [ ] Replace MinIO with S3 / GCS / Azure Blob; rotate access keys and use
      presigned URLs with a reasonable TTL (`PRESIGNED_URL_EXPIRY_SECONDS`).
- [ ] Put the Orders API behind an ingress with TLS and tune
      `RATE_LIMIT_DEFAULT` / `RATE_LIMIT_AUTH`.
- [ ] Scrape `/metrics` into Prometheus + wire up Grafana dashboards.
- [ ] Ship `structlog` JSON logs to your log pipeline.
- [ ] Add backups of `knowledge-base/` and `invoices/` (invoices are
      regenerated deterministically from Postgres, so they are recoverable).

## 10. Deliverables checklist

- [x] Operational chatbot (Docker Compose, one command)
- [x] RAG metier (FAQ, CGV, shipping, returns, payment - FR markdown)
- [x] Order-tracking API (FastAPI + Postgres with 10 edge-case orders + 20 products)
- [x] Prompt engineering (persona "Lea", tone, language rules, safety)
- [x] Web interface (Streamlit chat + trace panel + rich cards + attachment uploader)
- [x] Email-OTP auth + JWT + signed-in tools
- [x] Returns (RMA) + PDF invoice / return-label generation
- [x] Feedback collection (thumbs up/down persisted to Postgres)
- [x] Conversation persistence + reload on login
- [x] Prometheus metrics + rate limiting + structured logging
- [x] CI (ruff + pytest for both services)
- [x] Bilingual (FR / EN) detection + UI i18n
- [x] Client test scenarios - [`tests/test_cases.md`](tests/test_cases.md)
- [x] Project report - [`docs/report.md`](docs/report.md)
