# app/services/indexer.py
# ============================================================
# Builds and updates FAISS vector indexes
# Each subject gets its own .faiss file + _chunks.json sidecar
# Called after every document upload
# ============================================================
import os
import json
import hashlib
import numpy as np
import faiss
from typing import List, Dict, Optional
from loguru import logger
from tqdm import tqdm
from app.core.embedder import embed_batch
from app.services.parser import extract_text
from app.services.chunker import chunk_pages


def get_subject_dir(grade: str, subject: str) -> str:
    '''
    Return the path to a subject's directory, creating it if needed.
    
    Args:
        grade: e.g., 'class-1', 'class-2', 'class-10'
        subject: e.g., 'English', 'Maths', 'Science'
    
    Returns:
        Full path to the subject folder: knowledge_base/class-X/Subject/
    '''
    kb_dir = os.getenv('KNOWLEDGE_BASE_DIR', './knowledge_base')
    
    # Normalize grade format if needed
    if not grade.startswith('class-'):
        grade = f"class-{grade}"
    
    path = os.path.join(kb_dir, grade, subject)
    os.makedirs(path, exist_ok=True)
    return path


def get_index_paths(grade: str, subject: str):
    '''
    Get the paths for index and chunks files for a subject.
    
    Args:
        grade: Grade level (e.g., 'class-1')
        subject: Subject name (e.g., 'English')
    
    Returns:
        Tuple of (index_path, chunks_path)
    '''
    subject_dir = get_subject_dir(grade, subject)
    index_path = os.path.join(subject_dir, f'{subject}.faiss')
    chunks_path = os.path.join(subject_dir, f'{subject}_chunks.json')
    return index_path, chunks_path


def load_or_create_index(grade: str, subject: str, dim: int = 384):
    '''
    Load existing FAISS index or create a fresh one.
    
    Args:
        grade: Grade level (e.g., 'class-1')
        subject: Subject name (e.g., 'English')
        dim: Embedding dimension (384 for all-MiniLM-L6-v2)
    
    Returns:
        Tuple of (index, existing_chunks, index_path, chunks_path)
    '''
    index_path, chunks_path = get_index_paths(grade, subject)

    if os.path.exists(index_path) and os.path.exists(chunks_path):
        # Load existing index
        index = faiss.read_index(index_path)
        with open(chunks_path, 'r', encoding='utf-8') as f:
            existing_chunks = json.load(f)
        logger.info(f'Loaded existing index for {grade}/{subject}: {index.ntotal} vectors, {len(existing_chunks)} chunks')
    else:
        # Create new flat Inner Product index (for cosine similarity with normalized vectors)
        index = faiss.IndexFlatIP(dim)
        existing_chunks = []
        logger.info(f'Created new FAISS index for {grade}/{subject}')

    return index, existing_chunks, index_path, chunks_path


def save_index(index: faiss.Index, chunks: List[Dict], index_path: str, chunks_path: str):
    '''
    Save FAISS index and chunks metadata to disk.
    
    Args:
        index: FAISS index object
        chunks: List of chunk dictionaries
        index_path: Path to save .faiss file
        chunks_path: Path to save _chunks.json file
    '''
    # Save FAISS index
    faiss.write_index(index, index_path)
    
    # Save chunks metadata
    with open(chunks_path, 'w', encoding='utf-8') as f:
        json.dump(chunks, f, ensure_ascii=False, indent=2)
    
    logger.info(f'Saved index: {index.ntotal} vectors to {index_path}')
    logger.info(f'Saved chunks: {len(chunks)} chunks to {chunks_path}')


def index_document(
    filepath: str,
    grade: str,
    subject: str,
    doc_id: Optional[int] = None
) -> int:
    '''
    Full pipeline: file -> extract -> chunk -> embed -> index.
    Returns the number of chunks indexed.
    
    Args:
        filepath: Path to the document file (PDF, TXT, etc.)
        grade: Grade level (e.g., 'class-1')
        subject: Subject name (e.g., 'English')
        doc_id: Optional document ID (auto-generated if not provided)
    
    Returns:
        Number of chunks successfully indexed
    '''
    if not os.path.exists(filepath):
        logger.error(f"File not found: {filepath}")
        return 0
    
    source_name = os.path.basename(filepath)
    
    # Generate doc_id if not provided
    if doc_id is None:
        # Create a unique ID based on file path and modification time
        file_stat = os.stat(filepath)
        unique_str = f"{filepath}_{file_stat.st_mtime}"
        doc_id = int(hashlib.md5(unique_str.encode()).hexdigest()[:8], 16)
    
    logger.info(f'Indexing document: {source_name} for {grade}/{subject}')
    
    try:
        # Step 1: Extract text from document
        logger.info(f'Parsing: {source_name}')
        pages = extract_text(filepath)
        
        if not pages:
            logger.warning(f'No text extracted from {source_name} - document may be empty or unreadable')
            return 0
        
        logger.info(f'Extracted {len(pages)} pages from {source_name}')
        
        # Step 2: Split into chunks
        chunks = chunk_pages(pages, doc_id, source_name)
        logger.info(f'Created {len(chunks)} chunks from {source_name}')
        
        if not chunks:
            logger.warning('No chunks created — document may be empty or unreadable')
            return 0
        
        # Step 3: Embed all chunks in one batch (efficient)
        logger.info(f'Generating embeddings for {len(chunks)} chunks...')
        texts = [c['content'] for c in chunks]
        embeddings = embed_batch(texts)  # Shape: (N, 384)
        
        # Step 4: Load or create the subject's FAISS index
        index, existing_chunks, index_path, chunks_path = load_or_create_index(grade, subject)
        
        # Step 5: Adjust chunk IDs to be globally unique within the index
        offset = len(existing_chunks)
        for i, chunk in enumerate(chunks):
            chunk['id'] = offset + i
            # Add grade and subject metadata to each chunk
            chunk['grade'] = grade
            chunk['subject'] = subject
        
        # Step 6: Add new embeddings to the FAISS index
        # Normalize embeddings for inner product (cosine similarity)
        faiss.normalize_L2(embeddings)
        index.add(embeddings)
        
        # Step 7: Save updated index and chunks to disk
        all_chunks = existing_chunks + chunks
        save_index(index, all_chunks, index_path, chunks_path)
        
        logger.info(f'Successfully indexed {len(chunks)} chunks from {source_name}')
        return len(chunks)
        
    except Exception as e:
        logger.error(f'Failed to index document {filepath}: {e}')
        return 0


def index_subject_folder(grade: str, subject: str, force_reindex: bool = False) -> str:
    '''
    Index all documents in a subject folder.
    This is the main function called by the RAG pipeline when a subject is accessed.
    
    Args:
        grade: Grade level (e.g., 'class-1')
        subject: Subject name (e.g., 'English')
        force_reindex: If True, rebuilds index from scratch even if it exists
    
    Returns:
        Path to the created/updated index file
    '''
    subject_dir = get_subject_dir(grade, subject)
    index_path, chunks_path = get_index_paths(grade, subject)
    
    # Check if index already exists and we're not forcing reindex
    if not force_reindex and os.path.exists(index_path) and os.path.exists(chunks_path):
        logger.info(f'Index already exists for {grade}/{subject} at {index_path}')
        return index_path
    
    logger.info(f'Building index for {grade}/{subject}...')
    
    # Find all documents in the subject folder
    document_extensions = {'.pdf', '.txt', '.md', '.docx', '.html', '.htm'}
    documents = []
    
    for file in os.listdir(subject_dir):
        file_path = os.path.join(subject_dir, file)
        if os.path.isfile(file_path) and any(file.lower().endswith(ext) for ext in document_extensions):
            documents.append(file_path)
    
    if not documents:
        logger.warning(f'No documents found in {subject_dir}')
        # Create empty index anyway
        index, existing_chunks, index_path, chunks_path = load_or_create_index(grade, subject)
        save_index(index, [], index_path, chunks_path)
        return index_path
    
    logger.info(f'Found {len(documents)} documents to index in {subject_dir}')
    
    # Index each document
    total_chunks = 0
    for doc_path in documents:
        chunks_count = index_document(doc_path, grade, subject)
        total_chunks += chunks_count
    
    logger.info(f'Finished indexing {subject_dir}: {total_chunks} total chunks indexed')
    return index_path


def rebuild_all_indexes(force: bool = False):
    '''
    Rebuild all indexes for all grades and subjects in the knowledge base.
    Useful after updating the chunking strategy or embedding model.
    
    Args:
        force: If True, rebuilds even if indexes exist
    '''
    kb_dir = os.getenv('KNOWLEDGE_BASE_DIR', './knowledge_base')
    
    if not os.path.exists(kb_dir):
        logger.error(f'Knowledge base directory not found: {kb_dir}')
        return
    
    # Find all grade folders
    grades = [d for d in os.listdir(kb_dir) 
             if os.path.isdir(os.path.join(kb_dir, d)) and d.startswith('class-')]
    
    logger.info(f'Found grades: {grades}')
    
    for grade in grades:
        grade_path = os.path.join(kb_dir, grade)
        
        # Find all subject folders in this grade
        subjects = [d for d in os.listdir(grade_path) 
                   if os.path.isdir(os.path.join(grade_path, d))]
        
        for subject in subjects:
            logger.info(f'Processing {grade}/{subject}...')
            try:
                index_subject_folder(grade, subject, force_reindex=force)
            except Exception as e:
                logger.error(f'Failed to index {grade}/{subject}: {e}')
    
    logger.info('Finished rebuilding all indexes')


def get_index_info(grade: str, subject: str) -> Dict:
    '''
    Get information about an index: number of chunks, documents, etc.
    
    Args:
        grade: Grade level
        subject: Subject name
    
    Returns:
        Dictionary with index metadata
    '''
    index_path, chunks_path = get_index_paths(grade, subject)
    
    info = {
        'grade': grade,
        'subject': subject,
        'exists': False,
        'total_chunks': 0,
        'index_size_mb': 0,
        'documents': []
    }
    
    if os.path.exists(index_path) and os.path.exists(chunks_path):
        info['exists'] = True
        info['index_size_mb'] = round(os.path.getsize(index_path) / (1024 * 1024), 2)
        
        try:
            with open(chunks_path, 'r', encoding='utf-8') as f:
                chunks = json.load(f)
            info['total_chunks'] = len(chunks)
            
            # Get unique documents
            unique_docs = set()
            for chunk in chunks:
                if 'source' in chunk:
                    unique_docs.add(chunk['source'])
            info['documents'] = list(unique_docs)
            
        except Exception as e:
            logger.error(f'Failed to read chunks file: {e}')
    
    return info


def delete_subject_index(grade: str, subject: str) -> bool:
    '''
    Delete the index for a subject (useful for cleanup or reindexing).
    
    Args:
        grade: Grade level
        subject: Subject name
    
    Returns:
        True if successful, False otherwise
    '''
    index_path, chunks_path = get_index_paths(grade, subject)
    
    success = True
    if os.path.exists(index_path):
        os.remove(index_path)
        logger.info(f'Deleted index: {index_path}')
    
    if os.path.exists(chunks_path):
        os.remove(chunks_path)
        logger.info(f'Deleted chunks: {chunks_path}')
    
    return success