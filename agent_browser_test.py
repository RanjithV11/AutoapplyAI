import os
import json
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
from playwright.sync_api import sync_playwright

load_dotenv()

client = OpenAI(
    base_url=os.getenv("BASE_URL"),
    api_key=os.getenv("API_KEY")
)

MODEL = os.getenv("MODEL", "auto")

# Only allow the AI to interact with our local test form.
html_path = Path("test_form.html").resolve().as_uri()

def fill_application(name, email, position):
    page.locator("#name").fill(name)
    page.locator("#email").fill(email)
    page.locator("#position").fill(position)

    return {
        "name": page.locator("#name").input_value(),
        "email": page.locator("#email").input_value(),
        "position": page.locator("#position").input_value(),
        "status": "Form filled successfully. Not submitted."
    }


tools = [
    {
        "type": "function",
        "function": {
            "name": "fill_application",
            "description": "Fill the local job application test form.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "email": {"type": "string"},
                    "position": {"type": "string"}
                },
                "required": ["name", "email", "position"]
            }
        }
    }
]

messages = [
    {
        "role": "system",
        "content": """
        You are AutoApply AI.
        Use the fill_application tool to fill the test form.
        Use these details:
        Name: Ranjith Vemula
        Email: test@example.com
        Position: ServiceNow Analyst

        Never submit the form.
        """
    },
    {
        "role": "user",
        "content": "Fill the job application form."
    }
]

with sync_playwright() as p:

    browser = p.chromium.launch(headless=False)
    page = browser.new_page()

    page.goto(html_path)

    response = client.chat.completions.create(
        model=MODEL,
        messages=messages,
        tools=tools,
        tool_choice="required"
    )

    assistant_message = response.choices[0].message

    messages.append({
        "role": "assistant",
        "content": assistant_message.content,
        "tool_calls": [
            call.model_dump() for call in assistant_message.tool_calls
        ]
    })

    for call in assistant_message.tool_calls:

        if call.function.name == "fill_application":

            arguments = json.loads(call.function.arguments)

            result = fill_application(
                arguments["name"],
                arguments["email"],
                arguments["position"]
            )

            messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": json.dumps(result)
            })

    final_response = client.chat.completions.create(
        model=MODEL,
        messages=messages
    )

    print("\nAUTOAPPLY AI REPORT")
    print("----------------------")
    print(final_response.choices[0].message.content)

    print("\nBROWSER FORM VALUES")
    print("----------------------")
    print("Name:", page.locator("#name").input_value())
    print("Email:", page.locator("#email").input_value())
    print("Position:", page.locator("#position").input_value())

    input("\nPress ENTER to close browser...")
    browser.close()