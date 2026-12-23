"""Sample diagram specs built from stories checked for the plan (Dec 14 to 20, 2026)."""
from content_agent.diagrams import Architecture, Branch, Comparison, Diagram, Node, Side, Step, Workflow

ARCHITECTURE = Diagram(
    kind="architecture", kicker="Agent harnesses", title="An agent that acts\nby writing code",
    subtitle="How Prime Intellect's INTELLECT-4 turns tools into code it runs, and why the harness moved its score.",
    stat_number="63.0 → 71.6%", stat_note="Same weights on a Terminal-Bench subset. Only the harness around them changed.",
    architecture=Architecture(
        input=Node(title="Task", note="your goal, in words"),
        core=Node(title="INTELLECT-4", note="open weights, MIT license · 284B params, 13B active · 1M context"),
        link_label="writes Python", container_label="Persistent Python kernel",
        parts=[Node(title="Tools", note="every tool is a plain Python function"),
               Node(title="State", note="variables live across steps"),
               Node(title="Errors", note="tracebacks go straight back")],
        pills_label="its only native tools:", pills=["ipython", "wait"], loop_label="results"))

WORKFLOW = Diagram(
    kind="workflow", kicker="Computer use", title="Fast agents\nneed brakes",
    subtitle="How OpenAI's Skydive works through a task on your screen, simplified from its launch post.",
    stat_number="11 → 2 min", stat_note="Average time on OSWorld 2.1 tasks versus OpenAI's earlier computer use, at similar accuracy.",
    workflow=Workflow(loop=True, steps=[
        Step(title="Read the screen"), Step(title="Choose the next action"),
        Step(title="Real-time check", note="allowed?", branch=Branch(answer="no", title="Blocked", note="before it runs", tone="stop")),
        Step(title="Risky action?", note="sends a message or deletes a file",
             branch=Branch(answer="yes", title="Pauses for your OK", note="you review first", tone="pause")),
        Step(title="Act: click, type, scroll")],
        aside=Node(title="At any point", note="move your mouse and you take control back from the agent")))

COMPARISON = Diagram(
    kind="comparison", kicker="AI policy", title="What Claude's next Opus\nwill refuse to help with",
    subtitle="Anthropic's Dec 18 limits on LLM pretraining work, side by side.",
    comparison=Comparison(
        left=Side(label="Blocked", heading="LLM pretraining work", tone="minus",
                  items=["Pretraining data", "Tokenizers", "Model architectures", "Optimizers", "Scaling"]),
        right=Side(label="Still allowed", heading="ML outside LLMs, and more", tone="plus",
                   items=["Fraud detection models", "Recommender systems", "Financial models", "Most RL work*", "Most kernel work*"]),
        footnote="*on this model; later ones may add limits",
        flow_title="When a request is blocked",
        flow=["Request", "You see the block", "Earlier Claude answers"]))
