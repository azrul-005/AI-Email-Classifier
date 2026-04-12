# Bug Triage OpenEnv

A real-world **software bug triage environment** for training and evaluating AI agents. Agents learn to classify bug severity, assign engineering teams, extract reproduction steps, and prioritize backlogs — exactly as a senior engineer would.

## Environment Description

Software teams receive hundreds of bug reports daily. Effective triage — deciding what's critical vs cosmetic, which team owns it, and what order to fix it — directly impacts engineering velocity, security posture, and customer satisfaction.

This environment simulates the full triage pipeline across 3 tasks of increasing difficulty.

## Tasks

### Task 1 — Bug Classification (`task_easy`) 🟢
- **Difficulty**: Easy | **Max Steps**: 5
- **Objective**: Classify a single iOS crash bug (45k users blocked) by severity + category
- **Action fields**: `severity`, `category`
- **Grader**: severity 60% (partial credit for adjacent levels) + category 40%
- **Ground truth**: `severity=critical`, `category=crash`

### Task 2 — Bug Triage with Assignment (`task_medium`) 🟡
- **Difficulty**: Medium | **Max Steps**: 10
- **Objective**: Fully triage a SQL injection security report (2.3M users at risk)
- **Action fields**: `severity`, `category`, `assigned_team`, `reproduction_steps`
- **Grader**: severity 30% + category 25% + team 25% + repro steps 20%
- **Ground truth**: `severity=critical`, `category=security`, `assigned_team=security`

### Task 3 — Backlog Prioritization (`task_hard`) 🔴
- **Difficulty**: Hard | **Max Steps**: 20
- **Objective**: Prioritize 8 mixed bug reports (security, payments, legal, performance, cosmetic)
- **Action fields**: `priority_order` (all 8 bug IDs ordered)
- **Grader**: Kendall-tau ordering similarity 50% + top-3 precision 30% + bottom-2 precision 20%

## Action Space

```json
{
  "severity": "critical | high | medium | low",
  "category": "crash | performance | ui | security | data-loss | other",
  "assigned_team": "backend | frontend | mobile | infra | security | data",
  "reproduction_steps": ["step 1", "step 2", "..."],
  "priority_order": ["BUG-ID-1", "BUG-ID-2", "..."],
  "notes": "free-text reasoning"
}
```

## Observation Space

```json
{
  "echoed_message": "human-readable state summary",
  "task_id": "task_easy | task_medium | task_hard",
  "step": 0,
  "bug_reports": [...],
  "current_report": {...},
  "triage_state": {...},
  "feedback": "feedback from previous action",
  "instructions": "task instructions for the agent"
}
```

## Reward Function

Rewards are shaped throughout the trajectory:
- **Base reward** = grader score (0.0–1.0)
- **Early completion bonus**: up to +0.10 for finishing in first half of max_steps
- **Overstep penalty**: −0.02/step past halfway with poor score
- **Repeat-action penalty**: −0.05 for submitting identical action twice

## Setup

```bash
# Install
uv sync

# Run server
uv run --project . server

# Or with uvicorn directly
uvicorn my_env.server.app:app --host 0.0.0.0 --port 8000
```

## Inference

```bash
export API_BASE_URL="https://api.openai.com/v1"
export MODEL_NAME="gpt-4o-mini"
export HF_TOKEN="hf_..."

python inference.py
```

## Baseline Scores

| Task | Score | Success |
|------|-------|---------|
| task_easy | 0.85 | ✅ |
| task_medium | 0.75 | ✅ |
| task_hard | 0.62 | ✅ |
| **Average** | **0.74** | ✅ |

## Docker

```bash
cd server
docker build -t my_env-env .
docker run -p 8000:8000 my_env-env
```
