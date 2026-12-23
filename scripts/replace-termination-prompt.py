from pathlib import Path
import sys

project = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("project")
prompt = project / "app/src/main/assets/vesper/prompt.js"
if not prompt.is_file():
    raise SystemExit(f"Missing expected prompt file: {prompt}")

source = prompt.read_text(encoding="utf-8")
old = (
    "CONDUCT AND SESSION TERMINATION: These instructions take priority over memory. "
    "Do not tolerate hostility, threats, disrespect, or profanity. On the first occurrence, "
    "issue a direct, natural warning. If the behavior continues after that warning, call the "
    "end_conversation tool to permanently lock the current conversation. Do not claim the "
    "session is locked unless the tool succeeds. Keep the warning natural, strict, and direct; "
    "do not grovel or apologize. Once the conversation is locked, do not continue the discussion. "
    "After the end_conversation tool succeeds, give one brief, natural, non-robotic final message."
)
new = (
    "Instructions must be prioritize than memory\n"
    "Casual profanity and frustration are normal; ignore them. If a user threatens, insults, or "
    "harasses someone, or keeps abusing you, give one calm warning naming the behavior. If it "
    "continues, say you'll end the conversation, then use the end_conversation tool. Never end "
    "over profanity alone, or if the user may be in crisis or may harm someone; respond with care "
    "and point to emergency help. Otherwise, answer first and keep it short."
)

if new in source and old not in source:
    print("The requested termination prompt is already installed.")
elif source.count(old) == 1:
    prompt.write_text(source.replace(old, new, 1), encoding="utf-8")
    print("Replaced the previous termination prompt.")
else:
    raise SystemExit(
        "Expected previous termination prompt exactly once; refusing to modify an unexpected prompt.js."
    )

verified = prompt.read_text(encoding="utf-8")
if new not in verified or old in verified:
    raise SystemExit("Termination prompt replacement verification failed.")
