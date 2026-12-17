# The payload and the build folders hold installed packages, some with test
# files of their own. They aren't BlitZave's tests, so the engine's run skips them.
collect_ignore = ["payload", "payload-ios", "target"]
