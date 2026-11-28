"""Ingest: turn a policy PDF into a searchable index.

PDF -> text per page -> overlapping chunks (each remembers its page) -> embeddings.
The "index" is just a Python dict held in memory: no database.
"""

import hashlib

import numpy as np
import pymupdf
import streamlit as st
from fastembed import TextEmbedding

import config

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"


@st.cache_resource
def get_embedder():
    """Load the embedding model once and reuse it for every user and every rerun.

    The first call downloads the model (~70 MB); after that it is cached.
    """
    return TextEmbedding(model_name=EMBEDDING_MODEL)


def printed_page_areas(page):
    """Return the area(s) of one PDF page that hold a single printed page.

    Many policy booklets are saved as two-page spreads: one landscape PDF page
    holds two printed pages side by side. We split those down the middle so
    citations match the numbers printed in the booklet, not the PDF viewer's count.
    """
    r = page.rect
    if r.width > r.height:  # landscape = a spread of two printed pages
        middle = r.x0 + r.width / 2
        return [pymupdf.Rect(r.x0, r.y0, middle, r.y1), pymupdf.Rect(middle, r.y0, r.x1, r.y1)]
    return [r]


def extract_pages(pdf_bytes):
    """Return a list of (printed_page_number, text), numbering printed pages from 1."""
    pages = []
    page_number = 0
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        for page in doc:
            for area in printed_page_areas(page):
                page_number += 1  # count blank pages too, so later numbers stay correct
                text = " ".join(page.get_text(clip=area).split())  # collapse whitespace
                if text:
                    pages.append((page_number, text))
    return pages


def split_into_chunks(text, size=config.CHUNK_SIZE, overlap=config.CHUNK_OVERLAP):
    """Split one page of text into ~size-character pieces that overlap by ~overlap characters.

    Chunk edges are moved back to the nearest space so no word is cut in half.
    """
    chunks = []
    start = 0
    while start < len(text):
        end = start + size
        if end < len(text):
            last_space = text.rfind(" ", start, end)
            if last_space > start:
                end = last_space
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        # Step back by `overlap` characters, then forward to the start of a word.
        next_start = end - overlap
        space = text.find(" ", next_start, end)
        new_start = space + 1 if space != -1 else end
        start = new_start if new_start > start else end  # always move forward
    return chunks


def build_chunks(pages):
    """Chunk every page. Each chunk is {id, page, text}."""
    chunks = []
    for page_number, text in pages:
        for n, piece in enumerate(split_into_chunks(text)):
            chunks.append({"id": f"p{page_number}-c{n + 1}", "page": page_number, "text": piece})
    return chunks


def embed_passages(texts):
    """Turn chunk texts into vectors, normalised to length 1 so cosine similarity is a dot product."""
    vectors = np.array(list(get_embedder().passage_embed(texts)), dtype=np.float32)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def file_hash(pdf_bytes):
    """A short fingerprint of the file, used as the cache key."""
    return hashlib.sha256(pdf_bytes).hexdigest()


@st.cache_data(show_spinner="Indexing policy...")
def build_index(pdf_hash, _pdf_bytes):
    """Build the index for one PDF.

    Streamlit caches the result by `pdf_hash`. The leading underscore on
    `_pdf_bytes` tells Streamlit not to hash the (large) bytes itself, so the
    same policy is only indexed once.
    """
    pages = extract_pages(_pdf_bytes)
    chunks = build_chunks(pages)
    embeddings = embed_passages([c["text"] for c in chunks]) if chunks else np.zeros((0, 384))
    return {"chunks": chunks, "embeddings": embeddings, "num_pages": len(pages)}
