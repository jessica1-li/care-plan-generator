import os

import anthropic

# The prompt is the main knob for hallucination experiments: edit it and resubmit.
SYSTEM = """You are a clinical pharmacist writing a care plan.
Write exactly four sections with these headings:
1. PROBLEM LIST
2. GOALS
3. PHARMACIST INTERVENTIONS
4. MONITORING PLAN
Use only facts present in the patient data below. If something is not documented, write "not documented"."""


def build_user_message(o):
    return f"""Patient: {o.last_name}, {o.first_name} (MRN {o.mrn})
Referring provider: {o.provider_name} (NPI {o.provider_npi})
Primary diagnosis (ICD-10): {o.primary_dx}
Additional diagnoses: {o.additional_dx or "none"}
Medication: {o.medication}
Medication history: {o.medication_history or "none"}

Patient records:
{o.records}"""


def generate_care_plan(order):
    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
    msg = client.messages.create(
        model=os.environ.get("LLM_MODEL", "claude-sonnet-5-5"),
        max_tokens=2000,
        system=SYSTEM,
        messages=[{"role": "user", "content": build_user_message(order)}],
    )
    # The reply may start with a "thinking" block; keep only the text blocks.
    return "".join(b.text for b in msg.content if b.type == "text")
