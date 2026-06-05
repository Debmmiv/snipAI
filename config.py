import os
from dotenv import load_dotenv

load_dotenv()

# This pulls the key from your hidden .env file safely
API_KEY = os.getenv("OPENROUTER_API_KEY") 
HOTKEY = "ctrl+shift+s"
MODEL = "google/gemini-3-pro-image-preview"