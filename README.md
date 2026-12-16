# ledger-kit

Extrato público da engenharia de **execução e conciliação**. Sem estratégia, sem dados de conta e sem segredos.

Public extract of **execution and reconciliation** engineering. No strategy, no account data, no secrets.

---

## Português

### Problema que cada peça resolve

| Peça | Problema |
| --- | --- |
| Ordem com `client_order_id` | Sem ID estável, um timeout vira segunda ordem (compra/venda duplicada). Os quatro estados (`filled`, `rejected`, `unknown`, `partial`) separam recusa explícita, resultado ambíguo e execução incompleta. Em `unknown`, consulta-se a exchange pelo mesmo ID — **não se reenvia**. `not_found` logo após timeout permanece `unknown` até esgotar as consultas. |
| Journal `intent` / `order_unknown` | Se o processo cai depois do envio e antes do fill, o livro sozinho mente. `intent` registra a tentativa *antes* da chamada. `order_unknown` registra ambiguidade para bloquear o símbolo até a consulta. Esses eventos **não** alteram o livro. |
| `reconcile_books` | O journal de fills e as posições abertas divergem (perna fantasma, fill sem livro, `unknown` aplicado cedo demais). Função pura: só compara snapshots. |
| `reconcile_account` | O livro local e o saldo da conta divergem (saldo a mais, quantidade a menos, órfão na exchange). Função pura sobre saldos e preços já lidos. |
| Trava de instância | Dois executores na mesma conta competem pela mesma ordem. Lock de arquivo (e, se houver `DATABASE_URL` + SQLAlchemy, advisory lock). |
| Inventário de rotas | Rota de escrita sem auth é porta aberta. O teste percorre o app e exige `require_api_auth` em POST/PUT/PATCH/DELETE. |

### Como rodar os testes

```bash
cd ledger-kit
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=. pytest -q
```

Os testes usam uma venue inventada, journal temporário e lock de arquivo. Sem rede, sem exchange, sem `.env` real.

### O que este kit NÃO faz

- Não escolhe moedas, não ranqueia universo, não aplica filtros de regime.
- Não faz backtest, não grava trials, não lê caches de mercado.
- Não conecta a exchange, não guarda API keys, não lê journal de produção.
- Não envia alertas, não fala com mensageria.
- Não é o sistema completo de trading — só o núcleo de ordem, journal, conciliação e trava.

---

## English

### Problem each piece solves

| Piece | Problem |
| --- | --- |
| Order with `client_order_id` | Without a stable ID, a timeout becomes a second order (duplicate fill). The four states (`filled`, `rejected`, `unknown`, `partial`) separate an explicit reject, an ambiguous result, and an incomplete fill. On `unknown`, the venue is queried by the same ID — **the order is not resent**. A `not_found` right after timeout stays `unknown` until lookups are exhausted. |
| Journal `intent` / `order_unknown` | If the process dies after submit and before the fill, the book alone lies. `intent` records the attempt *before* the call. `order_unknown` records ambiguity so the symbol stays blocked until lookup. These events **do not** change the book. |
| `reconcile_books` | Fill journal and open positions drift (ghost leg, fill without book, `unknown` applied too early). Pure function: snapshot comparison only. |
| `reconcile_account` | Local book and account balances drift (extra inventory, short quantity, orphan on the venue). Pure function over already-fetched balances and prices. |
| Instance lock | Two executors on the same account race the same order. File lock (and, if `DATABASE_URL` + SQLAlchemy are present, an advisory lock). |
| Route inventory | An unauthenticated write route is an open door. The test walks the app and requires `require_api_auth` on POST/PUT/PATCH/DELETE. |

### How to run tests

```bash
cd ledger-kit
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=. pytest -q
```

Tests use an invented venue, a temporary journal, and a file lock. No network, no exchange, no real `.env`.

### What this kit does NOT do

- It does not pick coins, rank a universe, or apply regime filters.
- It does not backtest, write trials, or read market caches.
- It does not connect to an exchange, store API keys, or read a production journal.
- It does not send alerts or talk to a chat bot.
- It is not a full trading system — only order, journal, reconciliation, and lock.
