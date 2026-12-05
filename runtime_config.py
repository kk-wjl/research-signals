"""Select the CPU-only public demo when running on a small hosted instance."""

import os


HOSTED_DEMO = os.environ.get("RESEARCH_SIGNALS_HOSTED") == "1"
