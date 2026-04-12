# Copyright (c) Meta Platforms, Inc. and affiliates.
# All rights reserved.
#
# This source code is licensed under the BSD-style license found in the
# LICENSE file in the root directory of this source tree.

"""
Data models for the Bug Triage Environment.

An AI agent triages incoming software bug reports by classifying severity,
assigning to the correct engineering team, extracting reproduction steps,
and prioritizing backlogs.
"""

from typing import Any, Dict, List, Optional

from openenv.core.env_server.types import Action, Observation
from pydantic import Field


class MyAction(Action):
    """
    Action for the Bug Triage environment.

    The agent submits triage decisions for the current bug report or backlog.
    Not all fields are required for every task — only relevant ones are scored.
    """

    severity: Optional[str] = Field(
        default=None,
        description="Bug severity: critical | high | medium | low",
    )
    category: Optional[str] = Field(
        default=None,
        description="Bug category: crash | performance | ui | security | data-loss | other",
    )
    assigned_team: Optional[str] = Field(
        default=None,
        description="Team to assign to: backend | frontend | mobile | infra | security | data",
    )
    reproduction_steps: List[str] = Field(
        default_factory=list,
        description="Extracted reproduction steps as an ordered list",
    )
    priority_order: List[str] = Field(
        default_factory=list,
        description="Ordered list of bug IDs from highest to lowest priority (hard task)",
    )
    notes: str = Field(
        default="",
        description="Free-text reasoning or notes from the agent",
    )


class MyObservation(Observation):
    """
    Observation from the Bug Triage environment.

    Contains the current bug report(s), triage state, and feedback
    from the previous action.
    """

    # For logging compatibility with the sample inference script
    echoed_message: str = Field(
        default="",
        description="Human-readable summary of current state (for inference logging)",
    )

    task_id: str = Field(
        default="task_easy",
        description="Active task: task_easy | task_medium | task_hard",
    )
    step: int = Field(default=0, description="Current step number in the episode")
    bug_reports: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="All bug reports for this episode",
    )
    current_report: Optional[Dict[str, Any]] = Field(
        default=None,
        description="The specific report the agent should act on (easy/medium tasks)",
    )
    triage_state: Dict[str, Any] = Field(
        default_factory=dict,
        description="Running state of the triage session",
    )
    feedback: str = Field(
        default="",
        description="Human-readable feedback from the previous action",
    )
    instructions: str = Field(
        default="",
        description="Task instructions for the agent",
    )
