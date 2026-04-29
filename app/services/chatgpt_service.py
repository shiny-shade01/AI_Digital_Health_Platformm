from openai import OpenAI
import os

# Load from environment variable (IMPORTANT)
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

def ask_health_ai(user_message):
    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": "You are a medical assistant. Provide general health guidance only. Do not give prescriptions."
                },
                {
                    "role": "user",
                    "content": user_message
                }
            ],
            temperature=0.4
        )

        return response.choices[0].message.content

    except Exception as e:
        return f"AI Service Error: {str(e)}"