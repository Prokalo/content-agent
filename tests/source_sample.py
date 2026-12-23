from content_agent.platforms.source_post import SourcePost

ARTICLE = ("For the past year, Anthropic and HHMI Janelia Research Campus have been working with Arm. MHS, currently "
           "in research preview, lets agents control different devices from a single interface, with safety limits "
           "set for each device. Companies across the life sciences use it.")

POST = SourcePost(
    key_quote="with safety limits set for each device.",
    circle_phrase="single interface",
    note="the limits live on the device,\nnot in the prompt. finally.",
    opinion="I think safety limits belong with the thing an agent touches, not in the prompt.",
    linkedin_hook="The most important line in Anthropic's hardware announcement isn't about robots.",
    linkedin_why=("It's that each device has its own safety limits, and the agent works inside them. That's where "
                  "limits belong: not in the prompt, where the right input can talk a model out of them."),
    linkedin_wider="I think every agent tool should work this way. A database, a payments API, an inbox: the limit should live with the tool.",
    linkedin_close="It's still a research preview, and I'll be watching for the open source release.",
    instagram_hook="The line I'd underline in Anthropic's hardware news.",
    instagram_why="Every device keeps its own safety limits, and the agent works inside them. That's where limits belong.",
)
