# Copyright (c) Meta Platforms, Inc. and affiliates.
# All rights reserved.
#
# This source code is licensed under the BSD-style license found in the
# LICENSE file in the root directory of this source tree.

"""Bug Triage Environment Client."""

from typing import Dict

from openenv.core import EnvClient
from openenv.core.client_types import StepResult
from openenv.core.env_server.types import State

from .models import MyAction, MyObservation


class MyEnvV4Env(
    EnvClient[MyAction, MyObservation, State]
):
    """
    Client for the Bug Triage Environment.

    Maintains a persistent WebSocket connection to the environment server,
    enabling efficient multi-step triage sessions.

    Example:
        >>> with MyEnvV4Env(base_url="http://localhost:8000") as client:
        ...     result = client.reset()
        ...     print(result.observation.instructions)
        ...     result = client.step(MyAction(severity="critical", category="crash"))
        ...     print(result.reward)

    Example with Docker:
        >>> client = MyEnvV4Env.from_docker_image("my_env-env:latest")
        >>> try:
        ...     result = client.reset()
        ...     result = client.step(MyAction(severity="critical", category="crash"))
        ... finally:
        ...     client.close()
    """

    def _step_payload(self, action: MyAction) -> Dict:
        return {
            "severity": action.severity,
            "category": action.category,
            "assigned_team": action.assigned_team,
            "reproduction_steps": action.reproduction_steps,
            "priority_order": action.priority_order,
            "notes": action.notes,
        }

    def _parse_result(self, payload: Dict) -> StepResult[MyObservation]:
        obs_data = payload.get("observation", {})
        observation = MyObservation(
            echoed_message=obs_data.get("echoed_message", ""),
            task_id=obs_data.get("task_id", "task_easy"),
            step=obs_data.get("step", 0),
            bug_reports=obs_data.get("bug_reports", []),
            current_report=obs_data.get("current_report"),
            triage_state=obs_data.get("triage_state", {}),
            feedback=obs_data.get("feedback", ""),
            instructions=obs_data.get("instructions", ""),
            done=payload.get("done", False),
            reward=payload.get("reward"),
            metadata=obs_data.get("metadata", {}),
        )
        return StepResult(
            observation=observation,
            reward=payload.get("reward"),
            done=payload.get("done", False),
        )

    def _parse_state(self, payload: Dict) -> State:
        return State(
            episode_id=payload.get("episode_id"),
            step_count=payload.get("step_count", 0),
        )
