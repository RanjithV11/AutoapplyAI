import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

client = OpenAI(
    base_url=os.getenv("BASE_URL"),
    api_key=os.getenv("API_KEY")
)

tools = [
    {
        "type": "function",
        "function": {
            "name": "search_jobs",
            "description": "Search available job openings by job title",
            "parameters": {
                "type": "object",
                "properties": {
                    "job_title": {
                        "type": "string",
                        "description": "Job title to search"
                    }
                },
                "required": ["job_title"]
            }
        }
    }
]

try:
    response = client.chat.completions.create(
        model=os.getenv("MODEL", "auto"),
        messages=[
            {
                "role": "user",
                "content": "Use the search_jobs tool to find ServiceNow Analyst openings."
            }
        ],
        tools=tools,
        tool_choice="required"
    )

    message = response.choices[0].message

    print("\nTOOL CALL TEST")
    print("---------------------")
    print("Response:", message.content)
    print("Tool calls:", message.tool_calls)
    print("Finish reason:", response.choices[0].finish_reason)

except Exception as e:
    print("ERROR:", e)