"""Retrieval: find the chunks most similar in meaning to a question."""

import numpy as np

import config
from ingest import get_embedder


def search(index, query, top_k=config.TOP_K):
    """Return the top_k chunks for `query`, best first, each with id, page, text and score.

    Score is cosine similarity (1.0 = same meaning, around 0 = unrelated).
    The chunk vectors are already normalised, so a dot product gives cosine similarity.
    """
    if not index["chunks"]:
        return []

    query_vector = np.array(next(iter(get_embedder().query_embed(query))), dtype=np.float32)
    query_vector = query_vector / np.linalg.norm(query_vector)

    scores = index["embeddings"] @ query_vector         # one score per chunk
    best = np.argsort(scores)[::-1][:top_k]               # indices of the highest scores

    return [{**index["chunks"][i], "score": float(scores[i])} for i in best]
