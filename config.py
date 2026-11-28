"""All the settings you might want to tweak live here, in one place."""

MODEL = "claude-sonnet-5-5"

# Ingest: how we split the policy into chunks
CHUNK_SIZE = 800      # characters per chunk (approx)
CHUNK_OVERLAP = 150   # characters shared between neighbouring chunks

# Retrieval: how many chunks a search returns
TOP_K = 5

# Agent: maximum number of search_policy calls per question
MAX_AGENT_STEPS = 4
