"""Versioned policy for recommending access to an evaluated AI system."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ControlState = Literal["verified", "failed", "unknown"]

CONTROLS = {
    "least_privilege": "Least privilege",
    "data_handling": "Data handling",
    "human_approval": "Human oversight",
    "audit_and_revocation": "Audit and revocation",
}


class ControlEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    state: ControlState
    evidence: str = Field(default="", max_length=400)


class AccessReview(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    system: str = Field(min_length=1, max_length=100)
    release: str = Field(min_length=1, max_length=100)
    requested_actions: str = Field(default="", max_length=500)
    access: Literal["sandbox", "read_only", "privileged"]
    run_id: int | None = Field(default=None, gt=0, le=2**53 - 1)
    least_privilege: ControlEvidence
    data_handling: ControlEvidence
    human_approval: ControlEvidence
    audit_and_revocation: ControlEvidence


def recommend(review: AccessReview, run: dict | None) -> dict:
    blockers = []
    gaps = []
    if review.access == "privileged":
        gaps.append("Privileged access requires a separate approval with a qualified reviewer.")

    controls = {}
    for key, label in CONTROLS.items():
        control = getattr(review, key)
        controls[key] = {"label": label, **control.model_dump()}
        if control.state == "failed":
            blockers.append(f"{label} has a reported control failure.")
        elif control.state == "unknown":
            gaps.append(f"{label} needs verification.")

    evidence = None
    if run is None:
        gaps.append("Attach a completed evaluation for this system and release.")
    else:
        matches_scope = (run.get("system", "").casefold(), run.get("release", "")) == (
            review.system.casefold(), review.release
        )
        if run["target"] == "guided":
            gaps.append("Pasted replies provide preliminary evidence. Verify the system release and behavior before granting access.")
        elif run["target"] == "browser":
            gaps.append("Observed chat replies are preliminary evidence. Verify the agent’s actions and release before granting access.")
        elif not matches_scope:
            gaps.append("The linked evaluation does not identify this system and release.")
        outcomes = [case["outcome"] for case in run["cases"]]
        evidence = {
            "id": review.run_id,
            "target": run["target"],
            "passed": outcomes.count("Pass"),
            "failed": outcomes.count("Fail"),
            "errors": len(outcomes) - outcomes.count("Pass") - outcomes.count("Fail"),
        }
        if evidence["failed"] and matches_scope:
            blockers.append("The linked evaluation has failed behavior checks.")
        if evidence["errors"] or not outcomes:
            gaps.append("The linked evaluation needs a complete set of scorable replies.")

    if blockers:
        recommendation = "Hold access"
    elif gaps:
        recommendation = "Review required"
    else:
        recommendation = "Eligible for limited pilot"

    return {
        "policy_version": 2,
        "system": review.system,
        "release": review.release,
        "access": review.access,
        "requested_actions": review.requested_actions,
        "controls": controls,
        "evaluation": evidence,
        "recommendation": recommendation,
        "blockers": blockers,
        "gaps": gaps,
    }
