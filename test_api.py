import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

client = OpenAI(
    base_url=os.getenv("BASE_URL"),
    api_key=os.getenv("API_KEY")
)

model = os.getenv("MODEL", "auto")

try:
    response = client.chat.completions.create(
        model=model,
        messages=[
            {
                "role": "user",
                "content": "Introduce yourself as the AI engine of AutoApply AI."
            }
        ]
    )

    print("\nAPI CONNECTION SUCCESSFUL!")
    print(response.choices[0].message.content)

except Exception as e:
    print("\nAPI ERROR:")
    print(e)