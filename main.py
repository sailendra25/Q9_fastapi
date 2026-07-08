import time
import uuid
from collections import defaultdict, deque
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

app = FastAPI()

# -------------------------
# Configuration
# -------------------------
TOTAL_ORDERS = 49
RATE_LIMIT = 19
WINDOW = 10  # seconds

# Allow browser grader
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://exam.sanand.workers.dev",
        "https://app-f5d4jo.example.com",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)

# -------------------------
# In-memory storage
# -------------------------
idempotency_store = {}

client_requests = defaultdict(deque)


# -------------------------
# Rate limiting middleware
# -------------------------
@app.middleware("http")
async def rate_limit(request: Request, call_next):
    if request.method == "OPTIONS":
        return await call_next(request)

    client = request.headers.get("X-Client-Id")

    # No client ID -> don't rate limit
    if not client:
        return await call_next(request)

    now = time.time()
    bucket = client_requests[client]

    while bucket and bucket[0] <= now - WINDOW:
        bucket.popleft()

    if len(bucket) >= RATE_LIMIT:
        retry = max(1, int(WINDOW - (now - bucket[0])) + 1)
        return JSONResponse(
            status_code=429,
            content={"detail": "Rate limit exceeded"},
            headers={"Retry-After": str(retry)},
        )

    bucket.append(now)
    return await call_next(request)


# -------------------------
# Health
# -------------------------
@app.get("/")
def root():
    return {"status": "ok"}


# -------------------------
# Idempotent POST
# -------------------------
@app.post("/orders", status_code=201)
def create_order(
    request: Request,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
):

    if not idempotency_key:
        raise HTTPException(status_code=400, detail="Missing Idempotency-Key")

    if idempotency_key in idempotency_store:
        return idempotency_store[idempotency_key]

    order = {
        "id": str(uuid.uuid4()),
        "status": "created",
    }

    idempotency_store[idempotency_key] = order

    return order


# -------------------------
# Cursor Pagination
# -------------------------
@app.get("/orders")
def list_orders(limit: int = 10, cursor: Optional[str] = None):

    limit = max(1, min(limit, TOTAL_ORDERS))

    try:
        start = int(cursor) if cursor else 1
    except ValueError:
        start = 1

    if start < 1:
        start = 1

    if start > TOTAL_ORDERS:
        return {
            "items": [],
            "next_cursor": None,
        }

    end = min(start + limit - 1, TOTAL_ORDERS)

    items = [
        {
            "id": i,
            "status": "available",
        }
        for i in range(start, end + 1)
    ]

    next_cursor = str(end + 1) if end < TOTAL_ORDERS else None

    return {
        "items": items,
        "next_cursor": next_cursor,
    }
