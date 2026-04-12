# Copyright (c) Meta Platforms, Inc. and affiliates.
# All rights reserved.
#
# This source code is licensed under the BSD-style license found in the
# LICENSE file in the root directory of this source tree.

"""
Bug Triage Environment Implementation.

A real-world software engineering environment where an AI agent triages
incoming bug reports: classifying severity, assigning to engineering teams,
extracting reproduction steps, and prioritizing backlogs.

Three tasks of increasing difficulty:
  - task_easy:   Classify a single bug (severity + category)
  - task_medium: Full triage (severity + category + team + repro steps)
  - task_hard:   Prioritize a backlog of 8 bugs (Kendall-tau scored)
"""

import os
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

from openenv.core.env_server.interfaces import Environment
from openenv.core.env_server.types import State

try:
    from ..models import MyAction, MyObservation
except ImportError:
    from models import MyAction, MyObservation


# ---------------------------------------------------------------------------
# Bug report datasets
# ---------------------------------------------------------------------------

EASY_BUG: Dict[str, Any] = {
    "id": "BUG-1001",
    "title": "App crashes immediately on launch after latest update on iOS 17",
    "description": (
        "After updating to v4.2.1, the app crashes within 2 seconds of launch on "
        "all iOS 17 devices. The crash affects 100% of iOS 17 users (~45,000 users). "
        "Android users are unaffected. Crash report shows a null pointer exception in "
        "AuthenticationManager during token refresh. Users cannot log in or access any "
        "features. Revenue impact estimated at $50,000/day."
    ),
    "reporter": "crash-reporting-bot",
    "product_area": "mobile-auth",
    "steps_to_reproduce": (
        "1. Install app v4.2.1 on iOS 17 device\n"
        "2. Launch the application\n"
        "3. App crashes before login screen appears\n"
        "4. Crash: NullPointerException in AuthenticationManager.refreshToken():142"
    ),
    "environment": "iOS 17.0-17.4, App v4.2.1",
    "user_impact_count": 45000,
    "created_at": "2024-03-15T09:23:00Z",
}

MEDIUM_BUG: Dict[str, Any] = {
    "id": "BUG-2001",
    "title": "SQL injection vulnerability in user search endpoint allows data exfiltration",
    "description": (
        "A penetration tester discovered that /api/v2/users/search is vulnerable to "
        "SQL injection. By passing a crafted query parameter, an attacker can dump the "
        "entire users table including hashed passwords, emails, and PII. The endpoint "
        "does not sanitize input before constructing the SQL query. CVE has been reserved. "
        "Affects the backend REST API (Node.js + PostgreSQL). "
        "Estimated 2.3 million user records at risk."
    ),
    "reporter": "security-pentester@company.com",
    "product_area": "backend-api",
    "steps_to_reproduce": (
        "1. Navigate to https://api.example.com/api/v2/users/search\n"
        "2. Set query param: ?q=' OR '1'='1\n"
        "3. Observe all user records returned in response\n"
        "4. Advanced: ?q='; DROP TABLE sessions;--\n"
        "5. Confirmed via sqlmap — 3 injection points found"
    ),
    "environment": "Production, Node.js 18, PostgreSQL 14, API v2.7.3",
    "user_impact_count": 2300000,
    "created_at": "2024-03-15T14:45:00Z",
}

HARD_BACKLOG: List[Dict[str, Any]] = [
    {
        "id": "BUG-3001",
        "title": "Payment processing fails silently — charges applied but order not created",
        "description": "Race condition: users charged via Stripe but orders missing in DB. ~200 tx/day affected. Manual refunds required.",
        "product_area": "payments", "user_impact_count": 200,
    },
    {
        "id": "BUG-3002",
        "title": "Dashboard charts render slowly (8-12s) with large datasets",
        "description": "Enterprise customers with >10k records see 8-12s load times. Frontend fetches unpaginated data. ~50 enterprise accounts.",
        "product_area": "analytics-dashboard", "user_impact_count": 50,
    },
    {
        "id": "BUG-3003",
        "title": "Mobile app login button text misaligned on Android small screens",
        "description": "On Android devices <360dp width, login button text overflows. Cosmetic only. ~2% of Android users.",
        "product_area": "mobile-ui", "user_impact_count": 800,
    },
    {
        "id": "BUG-3004",
        "title": "Admin panel exposed without authentication on /admin route",
        "description": "The /admin route is accessible without authentication in production. Full CRUD on all user records and system settings.",
        "product_area": "admin-panel", "user_impact_count": 5000000,
    },
    {
        "id": "BUG-3005",
        "title": "Export to CSV corrupts non-ASCII characters (UTF-8 encoding bug)",
        "description": "CSV exports corrupt accented/CJK characters. Affects ~15% of user base (international customers). Data unusable in exports.",
        "product_area": "data-export", "user_impact_count": 750000,
    },
    {
        "id": "BUG-3006",
        "title": "Cron job runs at wrong time after daylight saving time change",
        "description": "Nightly report cron runs 1hr late after DST change. Low urgency — next DST transition is 6 months away.",
        "product_area": "scheduled-jobs", "user_impact_count": 300,
    },
    {
        "id": "BUG-3007",
        "title": "User data permanently deleted instead of soft-deleted on account close",
        "description": "Hard-deletes all records on account close instead of setting deleted_at. Violates GDPR 30-day recovery window. 23 accounts affected this week.",
        "product_area": "account-management", "user_impact_count": 23,
    },
    {
        "id": "BUG-3008",
        "title": "Search autocomplete leaks private document titles from other users",
        "description": "Search autocomplete endpoint exposes private file titles from other accounts. Active privacy breach on production. 1.2M users at risk.",
        "product_area": "search", "user_impact_count": 1200000,
    },
]

# Ground truth optimal priority order
HARD_GT_ORDER: List[str] = [
    "BUG-3004",  # Unauthenticated admin — full system compromise
    "BUG-3008",  # Privacy data leak — 1.2M users, active on prod
    "BUG-3001",  # Payment race condition — financial damage, 200 tx/day
    "BUG-3007",  # Hard delete — GDPR legal violation
    "BUG-3005",  # CSV UTF-8 — 750k users, data integrity
    "BUG-3002",  # Dashboard slow — 50 enterprise accounts, SLA risk
    "BUG-3006",  # DST cron — low urgency, 6 months away
    "BUG-3003",  # UI cosmetic — lowest impact
]

TASK_CONFIG: Dict[str, Any] = {
    "task_easy": {
        "name": "Bug Classification",
        "max_steps": 5,
        "instructions": (
            "Classify the bug report by severity (critical/high/medium/low) "
            "and category (crash/performance/ui/security/data-loss/other). "
            "Analyze carefully and provide your classification in the action fields."
        ),
    },
    "task_medium": {
        "name": "Bug Triage with Assignment",
        "max_steps": 10,
        "instructions": (
            "Triage the bug report: (1) classify severity and category, "
            "(2) assign to the correct engineering team (backend/frontend/mobile/infra/security/data), "
            "(3) extract the key reproduction steps as a list."
        ),
    },
    "task_hard": {
        "name": "Backlog Prioritization",
        "max_steps": 20,
        "instructions": (
            "Prioritize all 8 bug reports from highest to lowest priority. "
            "Consider: security risk, user impact, financial/legal consequences, and urgency. "
            "Return all 8 bug IDs in priority_order field."
        ),
    },
}


# ---------------------------------------------------------------------------
# Grader helpers
# ---------------------------------------------------------------------------

SEVERITY_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1}
CATEGORY_SET = {"crash", "performance", "ui", "security", "data-loss", "other"}
TEAM_SET = {"backend", "frontend", "mobile", "infra", "security", "data"}
REPEAT_PENALTY = 0.05
OVERSTEP_PENALTY = 0.02


def _norm(v: str) -> str:
    return (v or "").strip().lower().replace("_", "-").replace(" ", "-")


def _severity_score(pred: str, exp: str) -> float:
    p, e = _norm(pred), _norm(exp)
    if p not in SEVERITY_RANK:
        return 0.0
    if p == e:
        return 1.0
    diff = abs(SEVERITY_RANK[p] - SEVERITY_RANK[e])
    return {1: 0.5, 2: 0.2}.get(diff, 0.0)


def _exact_score(pred: str, exp: str, valid: set) -> float:
    p = _norm(pred)
    return 1.0 if (p in valid and p == _norm(exp)) else 0.0


def _repro_score(predicted: List[str], keywords: List[str]) -> float:
    if not predicted:
        return 0.0
    pred_text = " ".join(_norm(s) for s in predicted)
    pred_words = set(pred_text.split())
    matched = sum(
        1 for kw in keywords
        if any(w in pred_words for w in _norm(kw).split() if len(w) > 3)
    )
    score = matched / len(keywords) if keywords else 0.0
    if len(predicted) < 2:
        score *= 0.6
    return round(min(score, 1.0), 4)


def _kendall_tau(order1: List[str], order2: List[str]) -> float:
    n = len(order1)
    if n <= 1:
        return 1.0
    pos = {item: i for i, item in enumerate(order2)}
    concordant = discordant = 0
    for i in range(n):
        for j in range(i + 1, n):
            a, b = order1[i], order1[j]
            if a not in pos or b not in pos:
                continue
            if pos[a] < pos[b]:
                concordant += 1
            else:
                discordant += 1
    total = n * (n - 1) // 2
    return round((concordant - discordant) / total / 2 + 0.5, 4) if total else 1.0


def _top_k_prec(pred: List[str], exp: List[str], k: int) -> float:
    return sum(1 for x in pred[:k] if x in set(exp[:k])) / k


def grade_easy(action: Dict[str, Any]) -> Tuple[float, str]:
    sev = _severity_score(action.get("severity", ""), "critical")
    cat = _exact_score(action.get("category", ""), "crash", CATEGORY_SET)
    score = round(0.60 * sev + 0.40 * cat, 4)
    return score, f"severity={sev:.2f} category={cat:.2f}"


def grade_medium(action: Dict[str, Any]) -> Tuple[float, str]:
    sev = _severity_score(action.get("severity", ""), "critical")
    cat = _exact_score(action.get("category", ""), "security", CATEGORY_SET)
    team = _exact_score(action.get("assigned_team", ""), "security", TEAM_SET)
    repro = _repro_score(
        action.get("reproduction_steps", []),
        ["search", "endpoint", "sql", "injection", "payload", "sqlmap", "users", "dump"],
    )
    score = round(0.30 * sev + 0.25 * cat + 0.25 * team + 0.20 * repro, 4)
    return score, f"severity={sev:.2f} category={cat:.2f} team={team:.2f} repro={repro:.2f}"


def grade_hard(action: Dict[str, Any]) -> Tuple[float, str]:
    predicted = action.get("priority_order", [])
    if not predicted:
        return 0.0, "No priority_order provided"
    valid = set(HARD_GT_ORDER)
    clean = [x for x in predicted if x in valid]
    missing = [x for x in HARD_GT_ORDER if x not in clean]
    full = clean + missing
    coverage = len(clean) / len(HARD_GT_ORDER)
    tau = _kendall_tau(full, HARD_GT_ORDER)
    top3 = _top_k_prec(full, HARD_GT_ORDER, 3)
    bot2 = _top_k_prec(list(reversed(full[-2:])), list(reversed(HARD_GT_ORDER[-2:])), 2)
    score = round((0.50 * tau + 0.30 * top3 + 0.20 * bot2) * coverage, 4)
    return score, f"tau={tau:.3f} top3={top3:.2f} bot2={bot2:.2f} coverage={coverage:.2f}"


# ---------------------------------------------------------------------------
# Environment class
# ---------------------------------------------------------------------------

class MyEnvironment(Environment):
    """
    Bug Triage Environment.

    Real-world simulation of software bug triage: an AI agent reads bug
    reports and makes triage decisions (severity, category, team, repro
    steps, backlog priority). Three tasks of increasing difficulty.

    Reward is shaped across the trajectory:
      - Base reward = grader score (0.0–1.0)
      - Early completion bonus (up to +0.10)
      - Overstep penalty for dragging poor episodes
      - Repeat-action penalty
    """

    SUPPORTS_CONCURRENT_SESSIONS: bool = True

    def __init__(self):
        task_id = os.environ.get("TASK_ID", "task_easy")
        if task_id not in TASK_CONFIG:
            task_id = "task_easy"
        self._task_id = task_id
        self._max_steps = TASK_CONFIG[task_id]["max_steps"]
        self._state = State(episode_id=str(uuid4()), step_count=0)
        self._last_action: Optional[Dict[str, Any]] = None
        self._done = False

    def reset(self) -> MyObservation:
        self._state = State(episode_id=str(uuid4()), step_count=0)
        self._last_action = None
        self._done = False

        bug_reports, current_report = self._load_reports()
        summary = self._build_summary(bug_reports, current_report)

        return MyObservation(
            echoed_message=summary,
            task_id=self._task_id,
            step=0,
            bug_reports=bug_reports,
            current_report=current_report,
            triage_state={
                "task_id": self._task_id,
                "reports_total": len(bug_reports),
                "reports_processed": 0,
                "episode_id": self._state.episode_id,
            },
            feedback="",
            instructions=TASK_CONFIG[self._task_id]["instructions"],
            done=False,
            reward=0.0,
        )

    def step(self, action: MyAction) -> MyObservation:  # type: ignore[override]
        self._state.step_count += 1
        step = self._state.step_count
        action_dict = action.model_dump()

        # Grade
        raw_score, grade_reason = self._grade(action_dict)

        # Reward shaping
        repeat_penalty = 0.0
        if self._last_action and self._is_repeat(action_dict, self._last_action):
            repeat_penalty = REPEAT_PENALTY

        reward = raw_score
        if raw_score >= 0.70 and step <= self._max_steps // 2:
            reward += 0.10 * (1.0 - step / self._max_steps)
        if step > self._max_steps // 2 and raw_score < 0.40:
            reward -= OVERSTEP_PENALTY * (step - self._max_steps // 2)
        reward -= repeat_penalty
        reward = round(max(0.0, min(reward, 1.0)), 4)

        self._last_action = action_dict
        done = raw_score >= 0.70 or step >= self._max_steps
        self._done = done

        feedback = (
            f"Step {step} | score={raw_score:.3f} | reward={reward:.3f} | {grade_reason}"
        )
        if raw_score < 0.40:
            feedback += " | Hint: Re-read the bug report carefully."
        elif raw_score < 0.70:
            feedback += " | Hint: You are close — refine your answer."
        else:
            feedback += " | Good triage!"

        bug_reports, current_report = self._load_reports()

        return MyObservation(
            echoed_message=feedback,
            task_id=self._task_id,
            step=step,
            bug_reports=bug_reports,
            current_report=current_report,
            triage_state={
                "task_id": self._task_id,
                "reports_total": len(bug_reports),
                "reports_processed": len(bug_reports) if done else 0,
                "episode_id": self._state.episode_id,
                "raw_score": raw_score,
                "grade_reason": grade_reason,
            },
            feedback=feedback,
            instructions=TASK_CONFIG[self._task_id]["instructions"],
            done=done,
            reward=reward,
        )

    @property
    def state(self) -> State:
        return self._state

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _load_reports(self) -> Tuple[List[Dict], Optional[Dict]]:
        if self._task_id == "task_easy":
            return [EASY_BUG], EASY_BUG
        elif self._task_id == "task_medium":
            return [MEDIUM_BUG], MEDIUM_BUG
        else:
            return HARD_BACKLOG, None

    def _build_summary(
        self, reports: List[Dict], current: Optional[Dict]
    ) -> str:
        if current:
            return (
                f"[{self._task_id}] Bug: {current['id']} — {current['title'][:60]}..."
            )
        ids = ", ".join(r["id"] for r in reports)
        return f"[{self._task_id}] Backlog of {len(reports)} bugs: {ids}"

    def _grade(self, action_dict: Dict[str, Any]) -> Tuple[float, str]:
        if self._task_id == "task_easy":
            return grade_easy(action_dict)
        elif self._task_id == "task_medium":
            return grade_medium(action_dict)
        else:
            return grade_hard(action_dict)

    @staticmethod
    def _is_repeat(a1: Dict, a2: Dict) -> bool:
        for key in ["severity", "category", "assigned_team", "priority_order"]:
            v1, v2 = a1.get(key), a2.get(key)
            if isinstance(v1, list) and isinstance(v2, list):
                if v1 != v2:
                    return False
            elif str(v1 or "").lower() != str(v2 or "").lower():
                return False
        return True
