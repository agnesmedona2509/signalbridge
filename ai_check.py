"""A tiny test that your key and model name work. Prints OK or a plain reason.

Run:  python ai_check.py
"""
import ai_client

try:
    answer = ai_client.call_model("Reply with one word only.", "Reply with the word OK.", timeout=30)
    print("The AI service answered:", answer[:40])
    print("Tokens used:", ai_client.last_usage)
except ai_client.AIError as e:
    print("Problem:", e)