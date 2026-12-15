#!/usr/bin/env python3
"""Load test for CurMan's main read paths, with the standard library only.

Signs in a set of seeded accounts (backend/tests_load/seed.py), then runs that many virtual users
for a fixed time. Each one repeatedly opens the screens people use most (my work, notifications,
process lists and details, requirements, evidence, indicators and their trends) with a short pause
between requests, as a person would. Prints latency percentiles per endpoint and in total, the
error rate and the throughput, and exits non-zero when the 95th percentile or the error rate
exceeds the given limits.

    scripts/load-stack.sh                      # in one terminal
    scripts/load-test.py --users 40 --duration 120

The limits are defaults to start from, not agreed service levels; the institution sets those.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import random
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict

PASSWORD = os.environ.get("LOAD_PASSWORD", "Load-only-password-1")


class Client:
    def __init__(self, base: str) -> None:
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def _csrf(self) -> str:
        return next((c.value for c in self.jar if c.name == "csrftoken"), "")

    def request(self, method: str, path: str, body: object | None = None) -> tuple[int, object]:
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method)  # noqa: S310
        req.add_header("Accept", "application/json")
        req.add_header("Referer", self.base + "/")
        if data is not None:
            req.add_header("Content-Type", "application/json")
            req.add_header("X-CSRFToken", self._csrf())
        try:
            with self.opener.open(req, timeout=60) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            exc.read()
            return exc.code, None

    def login(self, username: str) -> None:
        self.request("GET", "/api/v1/auth/session/")
        status, _ = self.request(
            "POST", "/api/v1/auth/login/", {"username": username, "password": PASSWORD}
        )
        if status != 200:
            raise SystemExit(f"Sign-in failed for {username}: HTTP {status}")


def results(body: object) -> list[dict[str, object]]:
    if isinstance(body, dict) and isinstance(body.get("results"), list):
        return body["results"]
    return []


class VirtualUser(threading.Thread):
    def __init__(self, client: Client, stop_at: float, think: float, record) -> None:  # type: ignore[no-untyped-def]
        super().__init__(daemon=True)
        self.client, self.stop_at, self.think, self.record = client, stop_at, think, record
        self.rng = random.Random()  # noqa: S311 (request mix, not security)
        self.process_ids: list[int] = []
        self.definition_ids: list[int] = []

    def get(self, name: str, path: str) -> object:
        started = time.perf_counter()
        try:
            status, body = self.client.request("GET", path)
        except OSError:
            status, body = 0, None
        self.record(name, time.perf_counter() - started, status)
        return body

    def step(self) -> None:
        roll = self.rng.random()
        if roll < 0.15:
            self.get("my work", "/api/v1/workspace/my-work/")
        elif roll < 0.25:
            self.get("unread count", "/api/v1/notifications/unread-count/")
        elif roll < 0.40:
            body = self.get("process list", "/api/v1/quality/processes/?limit=10&offset=0")
            self.process_ids = [int(r["id"]) for r in results(body)] or self.process_ids
        elif roll < 0.50 and self.process_ids:
            pid = self.rng.choice(self.process_ids)
            self.get("process detail", f"/api/v1/quality/processes/{pid}/")
            self.get("process readiness", f"/api/v1/quality/processes/{pid}/readiness/")
        elif roll < 0.62 and self.process_ids:
            pid = self.rng.choice(self.process_ids)
            self.get("requirements", f"/api/v1/quality/requirements/?process={pid}&limit=50")
        elif roll < 0.72:
            self.get("evidence search", "/api/v1/evidence/items/?search=Evidencia&limit=10")
        elif roll < 0.82:
            self.get("activities", "/api/v1/quality/activities/?limit=10")
        elif roll < 0.92:
            body = self.get("indicator catalog", "/api/v1/indicators/definitions/?limit=10")
            self.definition_ids = [int(r["id"]) for r in results(body)] or self.definition_ids
        elif self.definition_ids:
            did = self.rng.choice(self.definition_ids)
            self.get("indicator trend", f"/api/v1/indicators/definitions/{did}/trend/")
        else:
            self.get("observations", "/api/v1/indicators/observations/?limit=10")

    def run(self) -> None:
        while time.monotonic() < self.stop_at:
            self.step()
            time.sleep(self.rng.uniform(0, 2 * self.think))


def race_check(base: str, sessions: int) -> bool:
    """Concurrency check: the same new indicator result is submitted at once from many sessions.
    Exactly one must be created; the others must be refused cleanly (4xx), never a 5xx."""
    clients = []
    for _ in range(sessions):
        client = Client(base)
        client.login("load-coord-0")
        clients.append(client)
    _status, body = clients[0].request("GET", "/api/v1/indicators/definitions/?search=ind-0-0")
    definition = results(body)[0]
    _status, body = clients[0].request("GET", "/api/v1/organization/units/?search=P000&limit=5")
    unit = next(r["id"] for r in results(body) if r.get("code") == "P000")
    period = f"race-{int(time.time())}"
    payload = {
        "definition": definition["id"],
        "period": period,
        "responsible_unit": unit,
        "numerator": "70",
        "denominator": "100",
        "source": "Prueba de concurrencia",
    }
    barrier = threading.Barrier(sessions)
    codes: list[int] = []
    lock = threading.Lock()

    def submit(client: Client) -> None:
        barrier.wait()
        code, _ = client.request("POST", "/api/v1/indicators/observations/", payload)
        with lock:
            codes.append(code)

    threads = [threading.Thread(target=submit, args=(c,)) for c in clients]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    created = codes.count(201)
    refused = sum(1 for c in codes if 400 <= c < 500)
    ok = created == 1 and refused == sessions - 1
    print(
        f"Concurrent duplicate submission ({sessions} sessions): {created} created, "
        f"{refused} refused, other {sorted(c for c in codes if c != 201 and not 400 <= c < 500)}"
        f": {'PASS' if ok else 'FAIL'}"
    )
    return ok


def pct(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(p / 100 * (len(ordered) - 1)))]


def main() -> int:
    parser = argparse.ArgumentParser(description="CurMan read-path load test")
    parser.add_argument("--base", default=f"http://127.0.0.1:{os.environ.get('LOAD_PORT', '8002')}")
    parser.add_argument("--users", type=int, default=40, help="concurrent signed-in users")
    parser.add_argument("--duration", type=int, default=120, help="seconds")
    parser.add_argument("--think", type=float, default=1.0, help="mean pause between requests (s)")
    parser.add_argument("--max-p95", type=float, default=1.0, help="limit for total p95 (s)")
    parser.add_argument("--max-errors", type=float, default=0.01, help="limit for error rate")
    parser.add_argument(
        "--race", type=int, default=20, help="sessions for the concurrency check (0 skips it)"
    )
    args = parser.parse_args()
    race_ok = race_check(args.base, args.race) if args.race else True

    # Coordinators, contributors and evaluators of every faculty, in turn.
    names = [f"load-coord-{f}" for f in range(10)]
    names += [f"load-contrib-{f}-{i}" for f in range(10) for i in range(5)]
    names += [f"load-eval-{f}-{i}" for f in range(10) for i in range(3)]
    names = ["load-quality", *names]
    clients = []
    for i in range(args.users):
        client = Client(args.base)
        client.login(names[i % len(names)])
        clients.append(client)

    samples: dict[str, list[float]] = defaultdict(list)
    errors: dict[str, int] = defaultdict(int)
    lock = threading.Lock()

    def record(name: str, seconds: float, status: int) -> None:
        with lock:
            samples[name].append(seconds)
            if status >= 500 or status == 0 or status == 429:
                errors[name] += 1

    started = time.monotonic()
    users = [VirtualUser(c, started + args.duration, args.think, record) for c in clients]
    for user in users:
        user.start()
    for user in users:
        user.join()
    elapsed = time.monotonic() - started

    every = [s for values in samples.values() for s in values]
    total_errors = sum(errors.values())
    print(
        f"{args.users} users, {elapsed:.0f} s, {len(every)} requests, "
        f"{len(every) / elapsed:.1f} req/s, errors {total_errors}"
    )
    print(f"{'endpoint':<22}{'n':>7}{'p50 ms':>9}{'p95 ms':>9}{'p99 ms':>9}{'max ms':>9}{'err':>5}")
    rows = sorted(samples.items(), key=lambda kv: -pct(kv[1], 95))
    for name, values in [*rows, ("TOTAL", every)]:
        err = total_errors if name == "TOTAL" else errors[name]
        print(
            f"{name:<22}{len(values):>7}"
            + "".join(f"{pct(values, p) * 1000:>9.0f}" for p in (50, 95, 99))
            + f"{max(values) * 1000:>9.0f}{err:>5}"
        )
    if not every:
        return 1
    p95 = pct(every, 95)
    rate = total_errors / len(every)
    ok = p95 <= args.max_p95 and rate <= args.max_errors and race_ok
    print(
        f"p95 {p95 * 1000:.0f} ms (limit {args.max_p95 * 1000:.0f}), "
        f"error rate {rate:.2%} (limit {args.max_errors:.0%}): {'PASS' if ok else 'FAIL'}"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
