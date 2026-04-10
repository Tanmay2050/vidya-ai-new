# app/core/rag_pipeline.py
# ============================================================
# RAG (Retrieval-Augmented Generation) pipeline
# Flow: question -> retrieve chunks -> build prompt -> LLM -> answer
# ============================================================
import os
from typing import List, Dict, Tuple
from loguru import logger
from app.core.retriever import hybrid_search
from app.core.llm_engine import generate_response, generate_streaming


def get_index_path(grade: str, subject: str) -> str:
    '''Build the path to the FAISS index for a given grade + subject.'''
    kb_dir = os.getenv('KNOWLEDGE_BASE_DIR', './knowledge_base')
    subject_path = os.path.join(kb_dir, grade, subject)
    index_filename = f"{subject}.faiss"
    index_path = os.path.join(subject_path, index_filename)
    logger.debug(f"Looking for index at: {index_path}")
    return index_path


def get_kb_path(grade: str, subject: str) -> str:
    '''Get the actual knowledge base folder path for a grade and subject.'''
    kb_dir = os.getenv('KNOWLEDGE_BASE_DIR', './knowledge_base')
    return os.path.join(kb_dir, grade, subject)


def validate_content_exists(grade: str, subject: str) -> bool:
    '''Check if there's any content for the given grade and subject.'''
    subject_path = get_kb_path(grade, subject)
    if not os.path.exists(subject_path):
        logger.warning(f"Path does not exist: {subject_path}")
        return False
    
    document_extensions = {'.pdf', '.txt', '.md', '.docx', '.html', '.htm'}
    for file in os.listdir(subject_path):
        if any(file.lower().endswith(ext) for ext in document_extensions):
            return True
    return False


def truncate_chunk(content: str, max_chars: int = 300) -> str:
    '''Truncate chunk content to fit within token limits.'''
    if len(content) > max_chars:
        return content[:max_chars] + "..."
    return content


def build_rag_prompt(question: str, context_chunks: List[Dict], grade: str, subject: str) -> str:
    '''
    Build a COMPACT prompt for the LLM to avoid context window overflow.
    '''
    # Limit to fewer chunks (3 instead of 6) and truncate each chunk
    max_chunks = 3
    max_chunk_chars = 300
    
    # Format retrieved chunks into a compact context block
    context_parts = []
    for i, chunk in enumerate(context_chunks[:max_chunks]):
        src = chunk.get('source', 'Unknown')
        if '/' in src or '\\' in src:
            src = os.path.basename(src)
        content = truncate_chunk(chunk['content'].strip(), max_chunk_chars)
        context_parts.append(f'[{i+1}] {src}: {content}')

    context_text = '\n\n'.join(context_parts)
    
    # Very compact system instruction
    system_msg = f'''You are VIDYA AI, a tutor for {subject} in {grade}.
Answer ONLY using the context below. Keep answers short (2-3 sentences).
If the answer is not in the context, say "I cannot find this in your materials."'''

    # Compact prompt format
    prompt = f'''<|begin_of_text|><|start_header_id|>system<|end_header_id|>
{system_msg}<|eot_id|>
<|start_header_id|>user<|end_header_id|>
Context:
{context_text}

Question: {question}<|eot_id|>
<|start_header_id|>assistant<|end_header_id|>'''

    # Log prompt size for debugging
    prompt_tokens = len(prompt) // 4
    logger.info(f"Prompt size: ~{prompt_tokens} tokens")
    
    return prompt


def build_fallback_answer(question: str, chunks: List[Dict], grade: str, subject: str) -> str:
    '''Fallback answer when LLM fails - returns retrieved chunks directly.'''
    answer = f"📚 **From your {grade} {subject} materials:**\n\n"
    answer += f"Based on your question: \"{question}\"\n\n"
    answer += "Here's what I found in your study materials:\n\n"
    
    for i, chunk in enumerate(chunks[:3], 1):
        source = os.path.basename(chunk.get('source', 'Unknown'))
        content = chunk['content'][:400]
        answer += f"**Source {i}** (from {source}):\n"
        answer += f"{content}\n\n"
        answer += "─" * 40 + "\n\n"
    
    return answer


def answer_question(
    question: str,
    grade: str,
    subject: str,
    top_k: int = 3
) -> Tuple[str, List[Dict]]:
    '''
    Main RAG function with reduced context size.
    '''
    # Validate grade and subject
    if not grade or not subject:
        error_msg = "Please select both a grade and subject."
        logger.error(error_msg)
        return error_msg, []
    
    # Normalize grade format if needed
    if not grade.startswith('class-'):
        grade = f"class-{grade}"
        logger.info(f"Normalized grade to: {grade}")
    
    # Check if content exists
    if not validate_content_exists(grade, subject):
        error_msg = f"📚 No content found for {grade} - {subject}."
        return error_msg, []
    
    # Get index path
    index_path = get_index_path(grade, subject)
    
    # Create index if needed
    if not os.path.exists(index_path):
        logger.info(f"Index not found, creating...")
        try:
            from app.services.indexer import index_subject_folder
            index_path = index_subject_folder(grade, subject)
            logger.info(f"Created index at {index_path}")
        except Exception as e:
            error_msg = f"⚠️ Error creating index: {str(e)}"
            return error_msg, []
    
    # Retrieve chunks
    logger.info(f'Retrieving context for {grade}/{subject}...')
    
    try:
        chunks = hybrid_search(index_path, question, top_k=top_k)
    except Exception as e:
        logger.error(f"Search failed: {e}")
        error_msg = f"⚠️ Could not search: {str(e)}"
        return error_msg, []
    
    if not chunks:
        return (f'📚 I couldn\'t find relevant content in your {grade} {subject} materials.', [])
    
    # Build prompt with compact context
    prompt = build_rag_prompt(question, chunks, grade, subject)
    
    # Generate response
    logger.info('Generating LLM response...')
    try:
        max_tokens = 150
        answer = generate_response(prompt, max_tokens=max_tokens)
        
        if not answer or len(answer) < 10:
            logger.warning("LLM returned short response, using fallback")
            answer = build_fallback_answer(question, chunks, grade, subject)
            
    except Exception as e:
        logger.error(f"LLM generation failed: {e}")
        answer = build_fallback_answer(question, chunks, grade, subject)
    
    logger.info(f"Successfully answered with {len(chunks)} source chunks")
    return answer, chunks


def answer_question_streaming(question: str, grade: str, subject: str, top_k: int = 3):
    '''Streaming version with compact prompts.'''
    
    if not grade or not subject:
        yield '❌ Please select both a grade and subject.'
        return
    
    if not grade.startswith('class-'):
        grade = f"class-{grade}"
    
    if not validate_content_exists(grade, subject):
        yield f'📚 No content found for {grade} - {subject}.'
        return
    
    index_path = get_index_path(grade, subject)
    
    if not os.path.exists(index_path):
        yield f'📚 Preparing materials...'
        try:
            from app.services.indexer import index_subject_folder
            index_path = index_subject_folder(grade, subject)
            yield f'✅ Ready!\n\n'
        except Exception as e:
            yield f'❌ Error: {str(e)}'
            return
    
    chunks = hybrid_search(index_path, question, top_k=top_k)
    
    if not chunks:
        yield f'📚 No relevant content found in {grade} {subject}.'
        return
    
    prompt = build_rag_prompt(question, chunks, grade, subject)
    
    try:
        for token in generate_streaming(prompt, max_tokens=150):
            yield token
    except Exception as e:
        logger.error(f"Streaming error: {e}")
        yield build_fallback_answer(question, chunks, grade, subject)