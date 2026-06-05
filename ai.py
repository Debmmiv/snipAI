import requests
import base64
from config import API_KEY, MODEL

def ask_claude(image_base64):
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }

    body = {
        "model": MODEL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{image_base64}"
                        }
                    },
                    {
                        "type": "text",
                        "text": "Look at this screenshot. If there is a question, answer it clearly and concisely. If it is multiple choice, state the correct letter and explain why."
                    }
                ]
            }
        ]
    }

    response = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers=headers,
        json=body
    )

    result = response.json()

    # Print the full response so we can see what's wrong
    print("API Response:", result)

    # Check for error in response
    if "error" in result:
        return f"API Error: {result['error']['message']}"

    if "choices" not in result:
        return f"Unexpected response: {result}"

    return result["choices"][0]["message"]["content"]