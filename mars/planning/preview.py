"""Human-readable plan preview without execution."""

from mars.planning.models import Plan


def preview_plan(plan: Plan) -> str:
    lines = ["PLAN", ""]
    for index, step in enumerate(plan.steps, start=1):
        dependency = f" (after {', '.join(step.depends_on)})" if step.depends_on else ""
        lines.append(f"{index}. {step.tool_name}: {step.arguments}{dependency}")
    lines.extend(["", f"Status: {plan.status}"])
    return "\n".join(lines)
