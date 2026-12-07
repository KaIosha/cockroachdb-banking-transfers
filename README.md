# Distributed Banking Transfer System (CockroachDB v23.1)

A fault-tolerant distributed banking transfer CLI built on a **3-node CockroachDB v23.1** cluster behind **HAProxy 3.4** using Python and `psycopg3`.

## Architecture & Distributed Design
- **3-Node CockroachDB v23.1 Cluster** (`roach1`, `roach2`, `roach3`) using Raft consensus to survive single-node failures.
- **HAProxy Load Balancer** (`localhost:26257`, stats UI on `http://localhost:8404`) distributing connections across all 3 nodes with health checks and automatic connection failover.
- **Distributed-Friendly Schema (`db/schema.sql`):**
  - `UUID` primary keys (`gen_random_uuid()`) prevent single-node write hotspots.
  - `idempotency_key UUID UNIQUE` on `transfers` guarantees idempotent retries.
  - `CHECK` constraints enforce `balance >= 0`, `amount > 0`, and `from_account_id != to_account_id`.
- **Fault-Tolerant Transactions (`app/db.py` & `app/banking.py`):**
  - **Serialization Retries:** Automatic retry loop with exponential backoff + jitter for `SerializationFailure` (`SQLSTATE 40001`).
  - **Contention Reduction:** Deterministic `SELECT ... ORDER BY id FOR UPDATE` locking before balance updates.
  - **Idempotent Writes:** Client-generated UUIDs + `ON CONFLICT DO NOTHING` prevent duplicate transfers on retries.
  - **Connection Failover:** `psycopg_pool.ConnectionPool` with health checks + automatic retry on `OperationalError`/`InterfaceError`.

## ERD & Schema
![ERD](erd_.png)
![ERD](Schema.png)

## Setup & Usage

### 1. Start the Cluster & HAProxy
```powershell
docker compose up -d
```
- CockroachDB Admin UI: `http://localhost:8080`
- HAProxy Stats UI: `http://localhost:8404`

### 2. Install Python Dependencies
```powershell
pip install -r app/requirements.txt
```

### 3. Apply the Database Schema
```powershell
Get-Content db\schema.sql | docker exec -i dist-db-template-roach1-1 cockroach sql --insecure
```

### 4. Run the Banking CLI
```powershell
python app/cli.py
```

### 5. Run Load & Stress Tests
```powershell
# Stress Test 2: Concurrent insertions, serialization retries & idempotency burst
python app/stress_test.py concurrent

# Load Test: 30s sustained load verifying all 3 nodes are utilized
python app/stress_test.py load

# Stress Test 1: Node failover (run `docker stop dist-db-template-roach2-1` in a 2nd terminal mid-test)
python app/stress_test.py failover
```