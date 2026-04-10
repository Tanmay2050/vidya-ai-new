# app/core/llm_engine.py
# ============================================================
# Local LLM wrapper using llama-cpp-python
# ============================================================
import os
from loguru import logger
from typing import Generator

_llm_instance = None


def get_llm():
    '''Load and return the local LLM.'''
    global _llm_instance
    if _llm_instance is None:
        models_dir = os.getenv('MODELS_DIR', './models')
        model_file = os.getenv('LLM_MODEL_FILENAME', 'Meta-Llama-3-8B-Instruct-Q5_K_M.gguf')
        model_path = os.path.join(models_dir, 'llm', model_file)

        if not os.path.exists(model_path):
            raise FileNotFoundError(
                f'LLM model not found at: {model_path}\n'
                f'Please download from HuggingFace and place in models/llm/'
            )

        logger.info(f'Loading LLM: {model_file} (this may take 20-30 seconds...)')
        logger.info(f'Model path: {model_path}')

        try:
            from llama_cpp import Llama
            
            _llm_instance = Llama(
                model_path=model_path,
                n_ctx=int(os.getenv('LLM_N_CTX', 1024)),
                n_threads=int(os.getenv('LLM_N_THREADS', 8)),
                n_gpu_layers=int(os.getenv('LLM_N_GPU_LAYERS', 0)),
                verbose=False,
                use_mmap=True,
            )
            logger.info('✅ LLM loaded and ready!')
        except ImportError:
            logger.error("llama-cpp-python not installed. Run: pip install llama-cpp-python")
            return None
        except Exception as e:
            logger.error(f"Failed to load LLM: {e}")
            return None
            
    return _llm_instance


def generate_response(prompt: str, max_tokens: int = 150) -> str:
    '''Generate a complete response.'''
    llm = get_llm()
    
    if llm is None:
        return "❌ AI model is not loaded properly."
    
    try:
        prompt_chars = len(prompt)
        estimated_tokens = prompt_chars // 4
        logger.info(f"Prompt: {prompt_chars} chars, ~{estimated_tokens} tokens, max_tokens={max_tokens}")
        
        output = llm(
            prompt,
            max_tokens=max_tokens,
            temperature=float(os.getenv('LLM_TEMPERATURE', 0.3)),
            top_p=0.9,
            top_k=40,
            repeat_penalty=1.1,
            stop=['<|eot_id|>', '<|end_of_text|>'],
        )
        return output['choices'][0]['text'].strip()
    except Exception as e:
        logger.error(f"LLM generation error: {e}")
        raise


def generate_streaming(prompt: str, max_tokens: int = 150) -> Generator[str, None, None]:
    '''Generate streaming response.'''
    llm = get_llm()
    
    if llm is None:
        yield "❌ AI model is not loaded properly."
        return
    
    try:
        stream = llm(
            prompt,
            max_tokens=max_tokens,
            temperature=float(os.getenv('LLM_TEMPERATURE', 0.3)),
            top_p=0.9,
            top_k=40,
            repeat_penalty=1.1,
            stream=True,
            stop=['<|eot_id|>', '<|end_of_text|>'],
        )
        for chunk in stream:
            token_text = chunk['choices'][0]['text']
            if token_text:
                yield token_text
    except Exception as e:
        logger.error(f"Streaming error: {e}")
        yield f" Error: {str(e)}"


def test_llm():
    '''Test function to verify LLM is working.'''
    print("\n" + "=" * 50)
    print("Testing LLM Engine...")
    print("=" * 50)
    
    llm = get_llm()
    
    if llm is None:
        print("❌ LLM failed to load")
        return False
    
    print("✅ LLM loaded successfully!")
    
    test_prompt = "<|begin_of_text|><|start_header_id|>user<|end_header_id|>\nSay 'Hello'\n<|eot_id|>\n<|start_header_id|>assistant<|end_header_id|>"
    
    try:
        response = generate_response(test_prompt, max_tokens=20)
        print(f"✅ Test response: {response[:50]}")
        return True
    except Exception as e:
        print(f"❌ Test failed: {e}")
        return False


if __name__ == "__main__":
    test_llm()