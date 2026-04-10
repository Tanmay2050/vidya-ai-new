# app/api/routes/chat.py
# ============================================================
# /api/chat endpoints — handles student questions
# POST /api/chat/ask -> returns full answer (blocking)
# POST /api/chat/stream -> returns streaming response (SSE)
# ============================================================
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Tuple
from loguru import logger
import json
import os

router = APIRouter()


class ChatRequest(BaseModel):
    '''Request body for the chat endpoints'''
    question: str = Field(..., description="The student's question")
    grade: str = Field(..., description="Grade level e.g., 'class-1', 'class-2'")
    subject: str = Field(..., description="Subject name e.g., 'English', 'Maths'")
    language: str = Field(default='en', description="Response language code")
    student_id: Optional[int] = Field(default=None, description="Optional student ID for tracking")


@router.post('/ask')
async def ask_question(req: ChatRequest):
    '''
    Answer a student question using RAG.
    Returns the full answer + source citations in one response.
    '''
    try:
        logger.info(f'Chat request received:')
        logger.info(f'  Question: {req.question[:100]}...')
        logger.info(f'  Grade: {req.grade}')
        logger.info(f'  Subject: {req.subject}')
        
        # Validate grade and subject
        if not req.grade or not req.subject:
            raise HTTPException(
                status_code=400, 
                detail="Both 'grade' and 'subject' are required"
            )
        
        # Import RAG pipeline
        from app.core.rag_pipeline import answer_question
        answer, sources = answer_question(
            question=req.question,
            grade=req.grade,
            subject=req.subject,
        )

        # Format sources
        formatted_sources = []
        for s in sources:
            formatted_sources.append({
                'source': s.get('source', 'Unknown'),
                'page': s.get('page_number', '?'),
                'excerpt': s['content'][:200] + '...' if len(s['content']) > 200 else s['content'],
                'score': round(s.get('rrf_score', 0), 4)
            })

        return {
            'answer': answer,
            'sources': formatted_sources,
            'question': req.question,
            'grade': req.grade,
            'subject': req.subject
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f'Chat error: {e}')
        raise HTTPException(status_code=500, detail=f'Internal error: {str(e)}')


@router.get('/test')
async def test_endpoint():
    '''Simple test endpoint to check if API is running'''
    return {'status': 'ok', 'message': 'Chat API is working'}


@router.get('/grades')
async def get_grades():
    '''Get list of all available grades'''
    import os
    
    kb_dir = os.getenv('KNOWLEDGE_BASE_DIR', './knowledge_base')
    
    if not os.path.exists(kb_dir):
        return {'grades': []}
    
    grades = [d for d in os.listdir(kb_dir) 
             if os.path.isdir(os.path.join(kb_dir, d)) and d.startswith('class-')]
    grades.sort(key=lambda x: int(x.split('-')[1]) if x.split('-')[1].isdigit() else 999)
    
    return {'grades': grades}


@router.get('/subjects/{grade}')
async def get_subjects(grade: str):
    '''Get list of available subjects for a specific grade'''
    import os
    
    kb_dir = os.getenv('KNOWLEDGE_BASE_DIR', './knowledge_base')
    grade_path = os.path.join(kb_dir, grade)
    
    if not os.path.exists(grade_path):
        raise HTTPException(status_code=404, detail=f"Grade '{grade}' not found")
    
    subjects = [d for d in os.listdir(grade_path) if os.path.isdir(os.path.join(grade_path, d))]
    subjects.sort()
    
    return {'grade': grade, 'subjects': subjects}