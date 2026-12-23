from content_agent.platforms.instagram import InstagramPost

POST = InstagramPost(
    category="Claude API",
    headline="Long turns now resume",
    what_it_is=("When a long answer gets cut off, Claude now returns the finished parts and a token. "
                "Send it back within 24 hours and the same turn continues."),
    how_to_implement=["Add the resumption beta header to long agent calls",
                      "Store the token and complete blocks when a turn pauses",
                      "Resend them to continue instead of restarting the turn",
                      "Cap resumes per turn, since earlier output is billed as input"],
    image_subject=("A single glass hourglass suspended in the void, its falling sand frozen mid-stream "
                   "and glowing emerald, with a thin ring of light around its waist"),
)
