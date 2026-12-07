from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from decimal import Decimal
import random
import sys
import time
import uuid

from db import open_pool, close_pool, run_transaction
from banking import create_account, transfer, get_total_balance


def get_gateway_node() -> int:
    return run_transaction(lambda c: c.execute("SELECT crdb_internal.node_id()").fetchone()[0])


def test_concurrent():
    """Stress Test 2: Simultaneous insertions, serialization retries, and idempotency."""
    print("=== STRESS TEST 2: CONCURRENT INSERTIONS & TRANSFERS ===")
    bal_before = get_total_balance()

    # 1. 100 simultaneous account insertions across 16 threads
    t0 = time.time()
    accounts = []
    with ThreadPoolExecutor(max_workers=16) as ex:
        futures = [
            ex.submit(create_account, f"User_{i}", Decimal("1000.00"))
            for i in range(100)
        ]
        for f in as_completed(futures):
            accounts.append(f.result()["id"])
    print(f"[OK] Inserted {len(accounts)} accounts concurrently in {time.time() - t0:.2f}s")

    expected_total = bal_before + Decimal("100000.00")

    # 2. 150 concurrent transfers on 20 shared accounts across 8 threads
    hot = accounts[:20]
    t0 = time.time()
    ok = 0
    with ThreadPoolExecutor(max_workers=8) as ex:
        futures = []
        for _ in range(150):
            src, dst = random.sample(hot, 2)
            futures.append(ex.submit(transfer, src, dst, Decimal("1.00")))
        for f in as_completed(futures):
            res = f.result()
            if not res["duplicate"]:
                ok += 1
    print(f"[OK] Completed {ok}/150 concurrent transfers in {time.time() - t0:.2f}s")

    # 3. 10 simultaneous duplicate transfers sharing ONE idempotency key
    shared_key = str(uuid.uuid4())
    src, dst = accounts[0], accounts[1]
    with ThreadPoolExecutor(max_workers=10) as ex:
        results = [
            f.result()
            for f in as_completed(
                [ex.submit(transfer, src, dst, Decimal("50.00"), shared_key) for _ in range(10)]
            )
        ]
    applied = sum(1 for r in results if not r["duplicate"])
    dupes = sum(1 for r in results if r["duplicate"])
    print(f"[OK] Idempotency burst (10 same-key requests): applied={applied}, duplicates_blocked={dupes}")

    # 4. Verify money conservation
    bal_after = get_total_balance()
    print(f"[CHECK] Expected total: {expected_total} | Actual total: {bal_after} | Match: {expected_total == bal_after}")


def test_load(duration_sec: int = 30):
    """Phase 4: Sustained load test proving all 3 CockroachDB nodes are utilized."""
    print(f"=== LOAD TEST ({duration_sec}s) — OPEN http://localhost:8080 & http://localhost:8404 ===")
    accounts = [create_account(f"LoadUser_{i}", Decimal("10000.00"))["id"] for i in range(20)]
    bal_before = get_total_balance()

    node_hits = Counter()
    completed = 0
    errors = 0
    stop_at = time.time() + duration_sec

    def worker():
        local_nodes = Counter()
        local_ok = 0
        local_err = 0
        while time.time() < stop_at:
            try:
                src, dst = random.sample(accounts, 2)
                transfer(src, dst, Decimal("1.00"))
                local_nodes[get_gateway_node()] += 1
                local_ok += 1
            except Exception as e:
                local_err += 1
                print(f"[ERR] {e}")
        return local_ok, local_err, local_nodes

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=8) as ex:
        for ok, err, nh in [f.result() for f in [ex.submit(worker) for _ in range(8)]]:
            completed += ok
            errors += err
            node_hits.update(nh)

    elapsed = time.time() - t0
    bal_after = get_total_balance()
    print(f"\n[DONE] Transfers: {completed} | Errors: {errors} | Throughput: {completed / elapsed:.1f} tx/sec")
    print(f"[NODES] Requests served per node ID: {dict(sorted(node_hits.items()))}")
    print(f"[CHECK] Money conserved: {bal_before == bal_after} ({bal_before} == {bal_after})")


def test_failover(duration_sec: int = 45):
    """Stress Test 1: Keep transferring while you kill 1 CockroachDB node."""
    print(f"=== STRESS TEST 1: NODE FAILOVER ({duration_sec}s) ===")
    print(">>> In a SECOND terminal, run:  docker stop dist-db-template-roach2-1")
    print(">>> Watch this terminal keep completing transfers without failing!\n")

    accounts = [create_account(f"FailoverUser_{i}", Decimal("10000.00"))["id"] for i in range(10)]
    bal_before = get_total_balance()

    stop_at = time.time() + duration_sec
    total_ok = 0
    total_err = 0
    tick = 0

    while time.time() < stop_at:
        tick += 1
        batch_ok = 0
        nodes_seen = set()
        for _ in range(10):
            try:
                src, dst = random.sample(accounts, 2)
                transfer(src, dst, Decimal("1.00"))
                nodes_seen.add(get_gateway_node())
                batch_ok += 1
                total_ok += 1
            except Exception as e:
                total_err += 1
                print(f"[ERR] {e}")
        print(f"[t={tick*2:>2}s] +{batch_ok} transfers (total={total_ok}, errors={total_err}) | active nodes={sorted(nodes_seen)}")
        time.sleep(1)

    bal_after = get_total_balance()
    print(f"\n[DONE] Total transfers: {total_ok} | Errors: {total_err}")
    print(f"[CHECK] Money conserved: {bal_before == bal_after} ({bal_before} == {bal_after})")
    print(">>> Remember to restart node 2:  docker start dist-db-template-roach2-1")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "concurrent"
    open_pool()
    try:
        if mode == "concurrent":
            test_concurrent()
        elif mode == "load":
            test_load(30)
        elif mode == "failover":
            test_failover(45)
        else:
            print("Usage: python app/stress_test.py [concurrent|load|failover]")
    finally:
        close_pool()