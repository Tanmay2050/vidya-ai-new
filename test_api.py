# test_api.py - Updated with longer timeout
import httpx
import asyncio
import json

async def test_api():
    """Test the chat API directly"""
    
    print("=" * 60)
    print("VIDYA AI API Test")
    print("=" * 60)
    
    # Test 1: Check if API is running
    print("\n1. Testing API connection...")
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get('http://127.0.0.1:8000/api/chat/test')
            print(f"   ✅ API Status: {response.status_code}")
            print(f"   Response: {response.json()}")
    except Exception as e:
        print(f"   ❌ API not reachable: {e}")
        return
    
    # Test 2: Get available grades
    print("\n2. Getting available grades...")
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get('http://127.0.0.1:8000/api/chat/grades')
            if response.status_code == 200:
                data = response.json()
                print(f"   ✅ Grades found: {data.get('grades', [])}")
            else:
                print(f"   ⚠️ Could not get grades: {response.status_code}")
    except Exception as e:
        print(f"   ⚠️ Error: {e}")
    
    # Test 3: Send a chat request with LONGER timeout (120 seconds)
    print("\n3. Sending chat request...")
    print("   ⏳ This may take 30-60 seconds as the AI processes...")
    
    payload = {
        "question": "What is the first lesson?",
        "grade": "class-1",
        "subject": "English"
    }
    
    print(f"   Request: {json.dumps(payload)}")
    
    try:
        # Increased timeout to 120 seconds (2 minutes)
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                'http://127.0.0.1:8000/api/chat/ask',
                json=payload
            )
            print(f"   Response Status: {response.status_code}")
            
            if response.status_code == 200:
                data = response.json()
                print(f"\n   ✅ Answer received!")
                print(f"   {'='*50}")
                print(f"   Answer: {data.get('answer', 'No answer')[:500]}")
                print(f"   {'='*50}")
                if data.get('sources'):
                    print(f"   📚 Sources found: {len(data['sources'])}")
            else:
                print(f"   ❌ Error: {response.text}")
    except httpx.TimeoutException:
        print("   ❌ Request timed out after 120 seconds")
        print("   The LLM is taking too long. Try:")
        print("   1. Reduce the model size (use Q4_K_M instead of Q5_K_M)")
        print("   2. Add more CPU threads in .env (LLM_N_THREADS=8)")
        print("   3. Use GPU if available (set LLM_N_GPU_LAYERS=-1)")
    except Exception as e:
        print(f"   ❌ Request failed: {e}")
    
    print("\n" + "=" * 60)
    print("Test complete!")

if __name__ == "__main__":
    asyncio.run(test_api())