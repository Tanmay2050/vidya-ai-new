# app/services/parser.py
# ============================================================
# Extracts raw text from uploaded documents
# Supports: PDF, PPTX, DOCX, TXT, and scanned images (via OCR)
# ============================================================
import os
from pathlib import Path
from typing import List, Dict, Optional
from loguru import logger
import fitz  # PyMuPDF — fast PDF parser
import pytesseract  # OCR for scanned/image PDFs
from PIL import Image
from pptx import Presentation
from docx import Document


def extract_from_pdf(filepath: str, use_ocr_fallback: bool = True) -> List[Dict]:
    '''
    Extract text from a PDF file page by page.
    Falls back to OCR if page has no extractable text (scanned PDF).
    
    Args:
        filepath: Path to PDF file
        use_ocr_fallback: If True, use OCR for scanned pages
    
    Returns: list of dicts with 'page', 'text' keys
    '''
    pages = []
    
    if not os.path.exists(filepath):
        logger.error(f"PDF file not found: {filepath}")
        return pages
    
    try:
        doc = fitz.open(filepath)
        logger.info(f"Opened PDF: {filepath} - {len(doc)} pages")
        
        for page_num, page in enumerate(doc):
            page_num_actual = page_num + 1
            text = page.get_text('text')  # Try direct text extraction first
            
            # If text is too short, it's probably a scanned page — use OCR
            if use_ocr_fallback and len(text.strip()) < 50:
                logger.debug(f'Page {page_num_actual}: using OCR fallback')
                try:
                    # Render page as image at 200 DPI for better OCR accuracy
                    zoom_matrix = fitz.Matrix(2.0, 2.0)  # 200 DPI (2x72)
                    pix = page.get_pixmap(matrix=zoom_matrix)
                    img = Image.frombytes('RGB', [pix.width, pix.height], pix.samples)
                    
                    # OCR with multiple language support (English + Hindi + Marathi)
                    # Configure Tesseract for Indian languages if needed
                    try:
                        text = pytesseract.image_to_string(img, lang='eng+hin+mar')
                    except:
                        # Fallback to English only if other languages not available
                        text = pytesseract.image_to_string(img, lang='eng')
                    
                    logger.debug(f'OCR extracted {len(text)} characters from page {page_num_actual}')
                    
                except Exception as e:
                    logger.warning(f'OCR failed for page {page_num_actual}: {e}')
                    text = ""
            
            if text.strip():  # Only include pages with actual content
                pages.append({
                    'page': page_num_actual, 
                    'text': text.strip(),
                    'char_count': len(text.strip())
                })
            else:
                logger.debug(f'Page {page_num_actual} has no extractable text')
        
        doc.close()
        logger.info(f"Extracted {len(pages)} pages with content from {os.path.basename(filepath)}")
        
    except Exception as e:
        logger.error(f"Failed to extract from PDF {filepath}: {e}")
    
    return pages


def extract_from_pptx(filepath: str) -> List[Dict]:
    '''
    Extract text from all slides in a PowerPoint file.
    Reads text from text boxes, table cells, and notes.
    
    Args:
        filepath: Path to PPTX file
    
    Returns: list of dicts with 'page', 'text' keys
    '''
    slides = []
    
    if not os.path.exists(filepath):
        logger.error(f"PPTX file not found: {filepath}")
        return slides
    
    try:
        prs = Presentation(filepath)
        logger.info(f"Opened PPTX: {filepath} - {len(prs.slides)} slides")
        
        for slide_num, slide in enumerate(prs.slides):
            slide_texts = []
            
            # Extract from shapes
            for shape in slide.shapes:
                # Text frames (regular text boxes)
                if shape.has_text_frame:
                    for para in shape.text_frame.paragraphs:
                        text = ' '.join([run.text for run in para.runs])
                        if text.strip():
                            slide_texts.append(text.strip())
                
                # Tables inside slides
                if hasattr(shape, 'has_table') and shape.has_table:
                    for row in shape.table.rows:
                        row_text = ' | '.join([cell.text.strip() for cell in row.cells])
                        if row_text.strip():
                            slide_texts.append(row_text)
                
                # Group shapes (nested)
                if hasattr(shape, 'shapes'):
                    for sub_shape in shape.shapes:
                        if sub_shape.has_text_frame:
                            for para in sub_shape.text_frame.paragraphs:
                                text = ' '.join([run.text for run in para.runs])
                                if text.strip():
                                    slide_texts.append(text.strip())
            
            # Extract speaker notes if available
            if slide.has_notes_slide:
                notes_slide = slide.notes_slide
                if notes_slide.notes_text_frame:
                    notes_text = notes_slide.notes_text_frame.text.strip()
                    if notes_text:
                        slide_texts.append(f"[Notes: {notes_text}]")
            
            if slide_texts:
                slides.append({
                    'page': slide_num + 1,
                    'text': '\n'.join(slide_texts),
                    'char_count': sum(len(t) for t in slide_texts)
                })
        
        logger.info(f"Extracted {len(slides)} slides with content from {os.path.basename(filepath)}")
        
    except Exception as e:
        logger.error(f"Failed to extract from PPTX {filepath}: {e}")
    
    return slides


def extract_from_docx(filepath: str) -> List[Dict]:
    '''
    Extract text from a Word document (treated as one 'page')
    
    Args:
        filepath: Path to DOCX file
    
    Returns: list of dicts with 'page', 'text' keys
    '''
    if not os.path.exists(filepath):
        logger.error(f"DOCX file not found: {filepath}")
        return []
    
    try:
        doc = Document(filepath)
        logger.info(f"Opened DOCX: {filepath}")
        
        paragraphs = []
        for para in doc.paragraphs:
            text = para.text.strip()
            if text:
                paragraphs.append(text)
        
        # Also extract from tables
        for table in doc.tables:
            for row in table.rows:
                row_text = ' | '.join([cell.text.strip() for cell in row.cells])
                if row_text:
                    paragraphs.append(row_text)
        
        full_text = '\n'.join(paragraphs)
        
        if full_text:
            return [{
                'page': 1, 
                'text': full_text,
                'char_count': len(full_text)
            }]
        else:
            logger.warning(f"No text extracted from DOCX: {filepath}")
            return []
            
    except Exception as e:
        logger.error(f"Failed to extract from DOCX {filepath}: {e}")
        return []


def extract_from_txt(filepath: str) -> List[Dict]:
    '''
    Extract text from a plain text file.
    
    Args:
        filepath: Path to TXT file
    
    Returns: list of dicts with 'page', 'text' keys
    '''
    if not os.path.exists(filepath):
        logger.error(f"TXT file not found: {filepath}")
        return []
    
    try:
        # Try different encodings
        encodings = ['utf-8', 'latin-1', 'cp1252', 'iso-8859-1']
        
        for encoding in encodings:
            try:
                with open(filepath, 'r', encoding=encoding, errors='ignore') as f:
                    text = f.read()
                    if text.strip():
                        logger.info(f"Extracted text from TXT using {encoding} encoding")
                        return [{
                            'page': 1, 
                            'text': text.strip(),
                            'char_count': len(text.strip())
                        }]
            except UnicodeDecodeError:
                continue
        
        logger.warning(f"Could not read TXT file with any encoding: {filepath}")
        return []
        
    except Exception as e:
        logger.error(f"Failed to extract from TXT {filepath}: {e}")
        return []


def extract_from_html(filepath: str) -> List[Dict]:
    '''
    Extract text from HTML/HTM files.
    
    Args:
        filepath: Path to HTML file
    
    Returns: list of dicts with 'page', 'text' keys
    '''
    try:
        from bs4 import BeautifulSoup
        
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            soup = BeautifulSoup(f.read(), 'html.parser')
            
            # Remove script and style elements
            for script in soup(["script", "style"]):
                script.decompose()
            
            # Get text
            text = soup.get_text()
            
            # Clean up whitespace
            lines = (line.strip() for line in text.splitlines())
            chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
            text = '\n'.join(chunk for chunk in chunks if chunk)
            
            if text:
                return [{
                    'page': 1,
                    'text': text,
                    'char_count': len(text)
                }]
        
    except ImportError:
        logger.warning("BeautifulSoup not installed. Install with: pip install beautifulsoup4")
        # Fallback: read raw text
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            text = f.read()
            if text:
                return [{'page': 1, 'text': text, 'char_count': len(text)}]
    
    return []


def extract_text(filepath: str) -> List[Dict]:
    '''
    Auto-detect file type and extract text.
    Main entry point — call this for any uploaded document.
    
    Args:
        filepath: Path to the document file
    
    Returns:
        List of page dictionaries with 'page', 'text', and optionally 'char_count'
    
    Raises:
        ValueError: If file type is unsupported
        FileNotFoundError: If file doesn't exist
    '''
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"File not found: {filepath}")
    
    ext = Path(filepath).suffix.lower()
    filename = os.path.basename(filepath)
    
    logger.info(f'Extracting text from: {filename} ({ext})')
    
    try:
        if ext == '.pdf':
            pages = extract_from_pdf(filepath)
        elif ext in ['.pptx', '.ppt']:
            pages = extract_from_pptx(filepath)
        elif ext in ['.docx', '.doc']:
            pages = extract_from_docx(filepath)
        elif ext == '.txt':
            pages = extract_from_txt(filepath)
        elif ext in ['.html', '.htm']:
            pages = extract_from_html(filepath)
        else:
            raise ValueError(f'Unsupported file type: {ext}. Supported: .pdf, .pptx, .docx, .txt, .html')
        
        # Log extraction summary
        total_chars = sum(page.get('char_count', len(page['text'])) for page in pages)
        logger.info(f'Extracted {len(pages)} pages, {total_chars} characters from {filename}')
        
        return pages
        
    except Exception as e:
        logger.error(f'Failed to extract text from {filename}: {e}')
        raise


def get_document_info(filepath: str) -> Dict:
    '''
    Get information about a document without extracting full text.
    
    Args:
        filepath: Path to document
    
    Returns:
        Dictionary with document metadata
    '''
    if not os.path.exists(filepath):
        return {'error': 'File not found'}
    
    ext = Path(filepath).suffix.lower()
    filename = os.path.basename(filepath)
    file_size = os.path.getsize(filepath)
    
    info = {
        'filename': filename,
        'extension': ext,
        'size_bytes': file_size,
        'size_mb': round(file_size / (1024 * 1024), 2)
    }
    
    # Try to get page count without full extraction
    try:
        if ext == '.pdf':
            doc = fitz.open(filepath)
            info['page_count'] = len(doc)
            doc.close()
        elif ext in ['.pptx', '.ppt']:
            prs = Presentation(filepath)
            info['page_count'] = len(prs.slides)
        elif ext in ['.docx', '.doc']:
            doc = Document(filepath)
            info['paragraph_count'] = len(doc.paragraphs)
    except Exception as e:
        logger.warning(f"Could not get document info: {e}")
    
    return info