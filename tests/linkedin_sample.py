"""A LinkedIn post as Claude would return it, for the Dec 2026 Resumable Messages beta
(Claude docs: build-with-claude/resumption)."""
from content_agent.platforms.linkedin import Component, Edge, LinkedInPost, Node

POST = LinkedInPost(
    category="Claude API",
    thesis="Long agent turns no longer have to restart when they run out of room.",
    mechanism=("When a turn stops at max_tokens, a server timeout or pause_turn, the API returns the finished "
               "blocks and a resumption token. Send both back and Claude continues the same turn. The token "
               "lasts 24 hours."),
    components=[Component(name="Complete blocks", function="Only whole blocks come back, so you never stitch half a tool call"),
                Component(name="Resumption token", function="Stands in for the cut-off block and expires after 24 hours"),
                Component(name="Resume cap", function="Each resume bills earlier output as input, so set a limit per turn")],
    result_or_tradeoff="Treat a pause as a normal state in your harness, and budget resumes like any retry loop.",
    diagram_title="A paused turn picks up where it stopped",
    nodes=[Node(id="req", label="Request", type="input"), Node(id="pause", label="Pause", type="process"),
           Node(id="tok", label="Token + blocks", type="highlight"), Node(id="res", label="Resume", type="process"),
           Node(id="done", label="Final answer", type="output")],
    edges=[Edge(**{"from": "req", "to": "pause", "label": "max_tokens"}), Edge(**{"from": "pause", "to": "tok"}),
           Edge(**{"from": "tok", "to": "res", "label": "within 24 h"}), Edge(**{"from": "res", "to": "done"}),
           Edge(**{"from": "res", "to": "pause", "label": "up to cap"})],
)
