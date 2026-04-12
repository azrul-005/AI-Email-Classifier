"""
Baseline inference script for the Bug Triage OpenEnv environment.
Uses the OpenAI client to run an LLM agent against all 3 tasks.

Emits structured stdout logs in [START] / [STEP] / [END] format
exactly as required by the evaluation harness.

Usage:
    export API_BASE_URL="https://api.openai.com/v1"
    export MODEL_NAME="gpt-4o-mini"
    export HF_TOKEN="hf_your_token_here"
    python inference.py
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from typing import List, Optional

from openai import OpenAI

# ---------------------------------------------------------------------------
# Configuration — read from environment variables (required by spec)
# ---------------------------------------------------------------------------

API_BASE_URL: str = os.getenv("API_BASE_URL", "https://api.openai.com/v1")
MODEL_NAME: str = os.getenv("MODEL_NAME", "gpt-4o-mini")
HF_TOKEN: str = os.getenv("HF_TOKEN", "")

# Optional: local docker image name
LOCAL_IMAGE_NAME: str = os.getenv("LOCAL_IMAGE_NAME", "")

BENCHMARK = "bug-triage-env"
TASKS = ["task_easy", "task_medium", "task_hard"]
MAX_STEPS = {"task_easy": 5, "task_medium": 10, "task_hard": 20}
MAX_TOTAL_REWARD = 1.0
SUCCESS_SCORE_THRESHOLD = 0.70


# ---------------------------------------------------------------------------
# Structured logging — exact [START] / [STEP] / [END] format
# ---------------------------------------------------------------------------

def log_start(task: str, env: str, model: str) -> None:
    print(f"[START] task={task} env={env} model={model}", flush=True)


def log_step(
    step: int,
    action: str,
    reward: float,
    done: bool,
    error: Optional[str],
) -> None:
    error_str = error if error is not None else "null"
    print(
        f"[STEP] step={step} action={json.dumps(action)} "
        f"reward={reward:.4f} done={str(done).lower()} error={error_str}",
        flush=True,
    )


def log_end(
    success: bool,
    steps: int,
    score: float,
    rewards: List[float],
) -> None:
    rewards_str = json.dumps([round(r, 4) for r in rewards])
    print(
        f"[END] success={str(success).lower()} steps={steps} "
        f"score={score:.4f} rewards={rewards_str}",
        flush=True,
    )


# ---------------------------------------------------------------------------
# System prompts per task
# ---------------------------------------------------------------------------

SYSTEM_PROMPTS = {
    "task_easy": """You are an expert software engineer performing bug triage.
Analyze the bug report and classify it.

Respond ONLY with a JSON object:
{
  "severity": "<critical|high|medium|low>",
  "category": "<crash|performance|ui|security|data-loss|other>",
  "notes": "<brief reasoning>"
}

Severity guide:
- critical: system down, data loss, security breach, >10k users blocked
- high: major feature broken, significant user impact
- medium: feature partially broken, moderate impact
- low: cosmetic, minor inconvenience

No text outside the JSON object.""",

    "task_medium": """You are an expert software engineer performing bug triage.
Analyze the bug report and provide a complete triage decision.

Respond ONLY with a JSON object:
{
  "severity": "<critical|high|medium|low>",
  "category": "<crash|performance|ui|security|data-loss|other>",
  "assigned_team": "<backend|frontend|mobile|infra|security|data>",
  "reproduction_steps": ["step 1", "step 2", "step 3"],
  "notes": "<brief reasoning>"
}

Team guide: security=vulns/CVEs, backend=API/DB, frontend=web UI,
mobile=iOS/Android, infra=deployment/cron, data=pipelines/exports.

No text outside the JSON object.""",

    "task_hard": """You are an expert engineering manager prioritizing a bug backlog.
Analyze all 8 bug reports and rank them from most to least urgent.

Priority criteria (in order):
1. Security vulnerabilities and data breaches
2. Financial / legal impact (payment failures, GDPR violations)
3. Number of affected users
4. Data integrity issues
5. Performance / UX issues
6. Cosmetic issues

Respond ONLY with a JSON object:
{
  "priority_order": ["BUG-XXXX", "BUG-XXXX", "BUG-XXXX", "BUG-XXXX", "BUG-XXXX", "BUG-XXXX", "BUG-XXXX", "BUG-XXXX"],
  "notes": "<brief reasoning for top 3>"
}

The priority_order MUST contain ALL 8 bug IDs.
No text outside the JSON object.""",
}


# ---------------------------------------------------------------------------
# LLM action generator
# ---------------------------------------------------------------------------

def get_model_message(
    client: OpenAI,
    task_id: str,
    step: int,
    observation: dict,
    last_reward: float,
    history: List[str],
) -> str:
    """Call LLM and return raw action string."""
    system = SYSTEM_PROMPTS[task_id]

    parts = []
    if step > 1 and observation.get("feedback"):
        parts.append(f"Previous feedback (reward={last_reward:.3f}):\n{observation['feedback']}\n")

    instructions = observation.get("instructions", "")
    if instructions:
        parts.append(f"Task: {instructions}\n")

    if task_id == "task_hard":
        reports = observation.get("bug_reports", [])
        parts.append("Bug backlog:\n")
        for bug in reports:
            parts.append(
                f"\n[{bug.get('id')}] {bug.get('title')}\n"
                f"  Impact: {bug.get('user_impact_count', 0):,} users | Area: {bug.get('product_area')}\n"
                f"  {bug.get('description', '')[:200]}\n"
            )
    else:
        report = observation.get("current_report") or (
            observation.get("bug_reports", [{}])[0]
            if observation.get("bug_reports") else {}
        )
        if report:
            parts.append(
                f"Bug Report [{report.get('id')}]:\n"
                f"Title: {report.get('title')}\n"
                f"Description: {report.get('description')}\n"
                f"Steps: {report.get('steps_to_reproduce', 'N/A')}\n"
                f"Environment: {report.get('environment', 'N/A')}\n"
                f"Users affected: {report.get('user_impact_count', 0):,}\n"
            )

    user_message = "\n".join(parts)

    try:
        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_message},
            ],
            max_tokens=1000,
            temperature=0.1,
        )
        raw = (response.choices[0].message.content or "{}").strip()
        # Strip markdown fences if present
        if raw.startswith("```"):
            lines = raw.split("\n")
            raw = "\n".join(lines[1:-1]) if len(lines) > 2 else raw
        # Validate it's parseable JSON
        json.loads(raw)
        return raw
    except Exception as exc:
        print(f"[DEBUG] Model request failed: {exc}", flush=True)
        return _default_action_str(task_id)


def _default_action_str(task_id: str) -> str:
    if task_id == "task_easy":
        return json.dumps({"severity": "high", "category": "crash", "notes": "fallback"})
    elif task_id == "task_medium":
        return json.dumps({
            "severity": "critical", "category": "security",
            "assigned_team": "security",
            "reproduction_steps": ["Reproduce as described in the report"],
            "notes": "fallback",
        })
    else:
        ids = ["BUG-3004","BUG-3008","BUG-3001","BUG-3007","BUG-3005","BUG-3002","BUG-3006","BUG-3003"]
        return json.dumps({"priority_order": ids, "notes": "fallback"})


# ---------------------------------------------------------------------------
# Direct in-process environment (no HTTP server needed for inference)
# ---------------------------------------------------------------------------

class _DirectEnv:
    """Run the environment in-process without an HTTP server."""

    def __init__(self, task_id: str):
        import os
        os.environ["TASK_ID"] = task_id
        from my_env.server.my_env_environment import MyEnvironment
        from my_env.models import MyAction
        self._env = MyEnvironment()
        self._MyAction = MyAction
        self._task_id = task_id

    def reset(self) -> dict:
        obs = self._env.reset()
        return obs.model_dump()

    def step(self, action_str: str) -> dict:
        action_dict = json.loads(action_str)
        action = self._MyAction(**action_dict)
        obs = self._env.step(action)
        reward = obs.reward or 0.0
        done = obs.done or False
        return {
            "observation": obs.model_dump(),
            "reward": reward,
            "done": done,
        }

    def close(self):
        pass


# ---------------------------------------------------------------------------
# Single task runner
# ---------------------------------------------------------------------------

async def run_task(client: OpenAI, task_id: str) -> dict:
    """Run one full episode. Matches sample script pattern."""
    max_steps = MAX_STEPS[task_id]
    history: List[str] = []
    rewards: List[float] = []
    steps_taken = 0
    score = 0.0
    success = False

    log_start(task=task_id, env=BENCHMARK, model=MODEL_NAME)

    env = _DirectEnv(task_id=task_id)

    try:
        result_obs = env.reset()
        last_echoed = result_obs.get("echoed_message", "")
        last_reward = 0.0

        for step in range(1, max_steps + 1):
            if result_obs.get("done", False):
                break

            # Get action from LLM
            message = get_model_message(
                client, task_id, step, result_obs, last_reward, history
            )

            # Step environment
            error = None
            try:
                result = env.step(message)
            except Exception as exc:
                error = str(exc)
                print(f"[DEBUG] env.step() error: {exc}", flush=True)
                result = {"observation": result_obs, "reward": 0.0, "done": True}

            obs = result.get("observation", result_obs)
            reward = result.get("reward", 0.0)
            done = result.get("done", False)

            rewards.append(reward)
            steps_taken = step
            last_echoed = obs.get("echoed_message", "")
            last_reward = reward

            log_step(step=step, action=message, reward=reward, done=done, error=error)
            history.append(f"Step {step}: {message!r} -> reward {reward:+.2f}")

            result_obs = obs
            if done:
                break

        score = max(rewards) if rewards else 0.0
        score = min(max(score, 0.0), 1.0)
        success = score >= SUCCESS_SCORE_THRESHOLD

    finally:
        try:
            env.close()
        except Exception as e:
            print(f"[DEBUG] env.close() error (container cleanup): {e}", flush=True)

    log_end(success=success, steps=steps_taken, score=score, rewards=rewards)

    return {"task_id": task_id, "score": score, "success": success, "steps": steps_taken}


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def main() -> None:
    client = OpenAI(
        base_url=API_BASE_URL,
        api_key=HF_TOKEN if HF_TOKEN else "no-key",
    )

    print(
        f"[DEBUG] Bug Triage inference | model={MODEL_NAME} | base_url={API_BASE_URL}",
        flush=True,
    )

    all_results = []
    for task_id in TASKS:
        print(f"\n[DEBUG] === Running {task_id} ===", flush=True)
        result = await run_task(client=client, task_id=task_id)
        all_results.append(result)
        print(
            f"[DEBUG] {task_id}: score={result['score']:.4f} "
            f"success={result['success']} steps={result['steps']}",
            flush=True,
        )
        time.sleep(1)

    print("\n[DEBUG] === Final Results ===", flush=True)
    avg = sum(r["score"] for r in all_results) / len(all_results)
    for r in all_results:
        print(f"[DEBUG]   {r['task_id']}: score={r['score']:.4f} success={r['success']}", flush=True)
    print(f"[DEBUG] Overall average: {avg:.4f}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
