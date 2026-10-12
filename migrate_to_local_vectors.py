"""Move the knowledge-base vectors from Pinecone to the local index file (VECTOR_STORE=local), without re-embedding.

    python migrate_to_local_vectors.py            # copy every vector of the Pinecone namespace into VECTOR_INDEX_PATH
    python migrate_to_local_vectors.py --check    # only count what is in Pinecone

Needs PINECONE_API_KEY (and the index / namespace settings) as they are now. It copies the vectors with their text
and metadata, saves the file, and records the files as indexed for the local store, so the app's next sync has
nothing to redo. Then set VECTOR_STORE=local in .env and restart; PINECONE_API_KEY can be removed after that.

Without Pinecone (a new server), skip this: with VECTOR_STORE=local the first start builds the file itself from
the documents (text extraction is cached, so only the embeddings are computed).
"""
import argparse
import time

from app.core.config import get_settings
from app.core.logging import setup_logging


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="count the vectors in Pinecone and stop")
    args = ap.parse_args()
    setup_logging()
    s = get_settings()
    if not s.pinecone_api_key:
        raise SystemExit("PINECONE_API_KEY is empty: nothing to import. With VECTOR_STORE=local the app builds the "
                         "index itself at startup.")
    from pinecone import Pinecone
    index = Pinecone(api_key=s.pinecone_api_key).Index(s.pinecone_index_name)
    stats = index.describe_index_stats()
    total = (stats.namespaces or {}).get(s.pinecone_namespace)
    print(f"Pinecone {s.pinecone_index_name}/{s.pinecone_namespace}: {total.vector_count if total else 0:,} vectors")
    if args.check:
        return

    from app.rag import vectorstore
    from app.rag.localvectors import LocalVectorStore, import_from_pinecone
    from app.services import knowledge_base as kb
    store = LocalVectorStore(s.vector_index_path, embed_query=vectorstore._query_vector,
                             embed_documents=lambda texts: vectorstore.get_embeddings().embed_documents(texts),
                             model=s.embedding_model, dim=s.embedding_dim)
    pinecone_key = f"pinecone:{s.pinecone_index_name}/{s.pinecone_namespace}"
    # The chunks the sync recorded as indexed: their ids are deterministic, so the namespace is not listed (one slow
    # request per 100 ids). Policy texts and uploads, if any, are added by the app itself at startup.
    ids = kb.indexed_chunk_ids(pinecone_key)
    print(f"{len(ids):,} knowledge-base chunks to copy ({len(store):,} already in {s.vector_index_path.name})")
    t = time.perf_counter()
    copied = import_from_pinecone(store, index, s.pinecone_namespace, ids=ids,
                                  on_progress=lambda m: print(f"  {m}", end="\r", flush=True))
    store.flush()
    print(f"\nCopied {copied:,} vectors to {s.vector_index_path} in {time.perf_counter() - t:.0f} s "
          f"({s.vector_index_path.stat().st_size / 1e6:.0f} MB)")
    done = kb.adopt_manifest(pinecone_key, "local", store)
    print(f"Sync records copied for {done['copied']} files.")
    if done["left_for_sync"]:
        print(f"{len(done['left_for_sync'])} files will be indexed by the next sync (vectors incomplete in Pinecone): "
              + ", ".join(done["left_for_sync"][:10]))
    print("\nNext: set VECTOR_STORE=local in .env and restart the app.")


if __name__ == "__main__":
    main()
