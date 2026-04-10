# app/core/retriever.py
# ============================================================
# Hybrid retriever: FAISS (semantic) + BM25 (keyword)
# Reciprocal Rank Fusion merges both result lists
# This beats either method alone for Q&A retrieval tasks
# ============================================================
import os
import json
import numpy as np
import faiss
from rank_bm25 import BM25Okapi
from typing import List, Dict, Tuple, Optional
from loguru import logger
from app.core.embedder import embed_text

# Cache: {index_path: faiss.Index} — avoid reloading same index repeatedly
_faiss_cache: Dict[str, faiss.Index] = {}
_chunk_cache: Dict[str, List[Dict]] = {}  # {index_path: [chunk_dicts]}


def load_faiss_index(index_path: str) -> Tuple[faiss.Index, List[Dict]]:
    '''
    Load a FAISS index and its corresponding chunk metadata from disk.
    Chunks JSON file stores: content, page_number, doc_id, source filename
    
    Raises:
        FileNotFoundError: If index or chunks file doesn't exist
        ValueError: If index is corrupted or empty
    '''
    if index_path in _faiss_cache:
        logger.debug(f"Using cached index: {index_path}")
        return _faiss_cache[index_path], _chunk_cache[index_path]

    if not os.path.exists(index_path):
        raise FileNotFoundError(f'FAISS index not found: {index_path}')
    
    # Check if chunks file exists
    chunks_path = index_path.replace('.faiss', '_chunks.json')
    if not os.path.exists(chunks_path):
        raise FileNotFoundError(f'Chunks metadata not found: {chunks_path}')

    try:
        # Load the binary FAISS index
        index = faiss.read_index(index_path)
        
        # Validate index has vectors
        if index.ntotal == 0:
            raise ValueError(f"Index is empty: {index_path}")
        
        logger.info(f"Index loaded: {index_path} ({index.ntotal} vectors)")

        # Load chunk metadata (stored as JSON alongside .faiss file)
        with open(chunks_path, 'r', encoding='utf-8') as f:
            chunks = json.load(f)
        
        # Validate chunks match index size
        if len(chunks) != index.ntotal:
            logger.warning(f"Chunks count ({len(chunks)}) doesn't match index vectors ({index.ntotal})")

        # Cache for this session
        _faiss_cache[index_path] = index
        _chunk_cache[index_path] = chunks

        return index, chunks
        
    except json.JSONDecodeError as e:
        logger.error(f"Invalid chunks JSON file: {chunks_path} - {e}")
        raise ValueError(f"Chunks metadata file is corrupted: {chunks_path}")
    except Exception as e:
        logger.error(f"Failed to load index: {index_path} - {e}")
        raise


def faiss_search(index_path: str, query: str, top_k: int = 6) -> List[Dict]:
    '''
    Semantic search using FAISS.
    Finds chunks whose meaning is closest to the query.
    Returns top_k chunks with their similarity scores
    
    Args:
        index_path: Path to FAISS index file
        query: User's question
        top_k: Number of results to return
    
    Returns:
        List of chunks with faiss_score and rank_faiss added
    '''
    try:
        index, chunks = load_faiss_index(index_path)
        
        # Generate query embedding
        query_vector = embed_text(query).reshape(1, -1)  # FAISS needs 2D array
        
        # Adjust top_k if index has fewer vectors
        actual_top_k = min(top_k, index.ntotal)
        
        # Search: returns distances and indices of top_k nearest vectors
        # Distance here is L2 (lower=more similar) since we didn't normalize
        distances, indices = index.search(query_vector, actual_top_k)

        results = []
        for dist, idx in zip(distances[0], indices[0]):
            if idx == -1 or idx >= len(chunks):  # -1 means no result found
                continue
            chunk = chunks[idx].copy()
            # Add a unique ID if not present
            if 'id' not in chunk:
                chunk['id'] = idx
            chunk['faiss_score'] = float(1.0 / (1.0 + dist))  # Convert distance to similarity
            chunk['rank_faiss'] = len(results) + 1
            results.append(chunk)
        
        logger.debug(f"FAISS search returned {len(results)} results")
        return results
        
    except FileNotFoundError as e:
        logger.warning(f"Index not found for search: {e}")
        return []
    except Exception as e:
        logger.error(f"FAISS search failed: {e}")
        return []


def bm25_search(chunks: List[Dict], query: str, top_k: int = 6) -> List[Dict]:
    '''
    Keyword search using BM25 algorithm.
    Good at finding exact term matches the semantic model might miss.
    
    Args:
        chunks: List of chunk dictionaries
        query: User's question
        top_k: Number of results to return
    
    Returns:
        List of chunks with bm25_score and rank_bm25 added
    '''
    if not chunks:
        logger.debug("No chunks provided for BM25 search")
        return []
    
    try:
        # Tokenize all chunk contents (simple word split)
        tokenized_corpus = [c['content'].lower().split() for c in chunks]
        bm25 = BM25Okapi(tokenized_corpus)

        # Score all chunks against the query
        query_tokens = query.lower().split()
        scores = bm25.get_scores(query_tokens)

        # Get top_k chunk indices by score
        top_indices = np.argsort(scores)[::-1][:top_k]

        results = []
        for rank, idx in enumerate(top_indices):
            if scores[idx] > 0:  # Only include chunks with non-zero score
                chunk = chunks[idx].copy()
                if 'id' not in chunk:
                    chunk['id'] = idx
                chunk['bm25_score'] = float(scores[idx])
                chunk['rank_bm25'] = rank + 1
                results.append(chunk)
        
        logger.debug(f"BM25 search returned {len(results)} results")
        return results
        
    except Exception as e:
        logger.error(f"BM25 search failed: {e}")
        return []


def reciprocal_rank_fusion(faiss_results: List[Dict], bm25_results: List[Dict], k: int = 60) -> List[Dict]:
    '''
    Merge FAISS and BM25 results using Reciprocal Rank Fusion (RRF).
    RRF score = 1/(k + rank_in_list1) + 1/(k + rank_in_list2)
    k=60 is a standard constant that prevents top ranks from dominating.
    
    Args:
        faiss_results: Results from FAISS search
        bm25_results: Results from BM25 search
        k: RRF constant (default 60)
    
    Returns:
        Merged and sorted list of chunks with rrf_score added
    '''
    scores: Dict[str, float] = {}  # chunk_id -> RRF score
    chunks_map: Dict[str, Dict] = {}  # chunk_id -> chunk dict

    # Add FAISS scores
    for rank, chunk in enumerate(faiss_results):
        cid = str(chunk.get('id', f'faiss_{rank}'))
        scores[cid] = scores.get(cid, 0) + 1.0 / (k + rank + 1)
        chunks_map[cid] = chunk

    # Add BM25 scores
    for rank, chunk in enumerate(bm25_results):
        cid = str(chunk.get('id', f'bm25_{rank}'))
        scores[cid] = scores.get(cid, 0) + 1.0 / (k + rank + 1)
        # Merge chunk data (prefer FAISS version if both exist)
        if cid not in chunks_map:
            chunks_map[cid] = chunk

    # Sort by combined RRF score (descending)
    sorted_ids = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)

    merged = []
    for cid in sorted_ids:
        chunk = chunks_map[cid].copy()
        chunk['rrf_score'] = scores[cid]
        merged.append(chunk)
    
    logger.debug(f"RRF fusion merged {len(faiss_results)} FAISS + {len(bm25_results)} BM25 = {len(merged)} unique results")
    return merged


def hybrid_search(index_path: str, query: str, top_k: int = 6) -> List[Dict]:
    '''
    Main retrieval function — combines FAISS + BM25 + RRF.
    This is called by the RAG pipeline for every student question.
    
    Args:
        index_path: Path to FAISS index file
        query: User's question
        top_k: Number of final results to return
    
    Returns:
        List of top_k chunks (or fewer if not enough results)
    '''
    try:
        # Load index and chunks
        _, chunks = load_faiss_index(index_path)
        
        # Perform both searches
        faiss_res = faiss_search(index_path, query, top_k=top_k * 2)  # Get extra for fusion
        bm25_res = bm25_search(chunks, query, top_k=top_k * 2)
        
        # If no results from either search
        if not faiss_res and not bm25_res:
            logger.warning(f"No results found for query: {query[:50]}...")
            return []
        
        # Merge results using RRF
        merged = reciprocal_rank_fusion(faiss_res, bm25_res)
        
        # Return top_k results
        final_results = merged[:top_k]
        
        logger.info(f"Hybrid search returned {len(final_results)} results (asked for {top_k})")
        return final_results
        
    except FileNotFoundError as e:
        logger.error(f"Index not found for hybrid search: {e}")
        return []
    except Exception as e:
        logger.error(f"Hybrid search failed: {e}")
        return []


def clear_cache():
    '''Clear the FAISS and chunks cache - useful for reloading updated indexes'''
    global _faiss_cache, _chunk_cache
    _faiss_cache.clear()
    _chunk_cache.clear()
    logger.info("Retriever cache cleared")